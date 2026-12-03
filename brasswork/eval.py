"""Measure the drafting step on labelled_sample.jsonl and write output/eval.md.

    python -m brasswork.eval --labelled data/labelled_sample.jsonl --output output [--offline]
                             [--runs N] [--limit N] [--label NAME] [--yes] [--report-only]

It runs the TEXT layer, the same code the pipeline uses (offline_drafter.draft_text
or LLMDrafter.draft_text), on every sample, because the labelled samples only have
experience and project_idea. Every number in eval.md is computed here from the saved
raw results; nothing is typed in by hand.

Raw results go to <output>/eval_runs/<label>.jsonl (first line: meta, then one line
per sample per run). eval.md is rebuilt from ALL label files in that folder, so the
offline drafter, a hosted model and a local model can be compared without calling
any model again.

Repeated model runs never use the cache: otherwise run-to-run variation would be
a fake 0.
"""

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from brasswork import metrics
from brasswork.offline_drafter import draft_text as offline_draft_text
from brasswork.offline_drafter import keyword_matches
from brasswork.schema import ALLOWED_TAGS

ESTIMATED_SECONDS_PER_CALL = 10  # used only for the "this will take about..." message


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m brasswork.eval", description="Evaluate the drafting step.")
    parser.add_argument("--labelled", default="data/labelled_sample.jsonl", help="labelled samples (JSONL)")
    parser.add_argument("--areas", default=None, help="areas.json (default: next to the labelled file)")
    parser.add_argument("--output", default="output", help="folder for eval.md and eval_runs/")
    parser.add_argument("--offline", action="store_true", help="evaluate the offline drafter (no network, no key)")
    parser.add_argument("--runs", type=int, default=None, help="repeat runs (default 3 with a model, 1 offline)")
    parser.add_argument("--limit", type=int, default=None, help="only the first N samples")
    parser.add_argument("--label", default=None, help="name for these results (default: 'offline' or the model name)")
    parser.add_argument("--yes", action="store_true", help="don't ask before making model calls")
    parser.add_argument("--report-only", action="store_true", help="rebuild eval.md from saved results, no drafting")
    args = parser.parse_args(argv)

    output_dir = Path(args.output)
    runs_dir = output_dir / "eval_runs"
    runs_dir.mkdir(parents=True, exist_ok=True)

    if not args.report_only:
        samples = load_samples(Path(args.labelled))[: args.limit]
        if args.offline:
            meta, rows = evaluate_offline(samples, args)
        else:
            meta, rows = evaluate_model(samples, args)
            if meta is None:
                return  # not confirmed, or no settings
        save_results(runs_dir / f"{meta['label']}.jsonl", meta, rows)
        print(f"Saved raw results to {runs_dir / (meta['label'] + '.jsonl')}")

    results = load_all_results(runs_dir)
    report = render_report(results)
    (output_dir / "eval.md").write_text(report, encoding="utf-8")
    print(f"Wrote {output_dir / 'eval.md'} ({len(results)} result set(s): {', '.join(results)})")


def load_samples(path):
    samples = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            samples.append(json.loads(line))
    return samples


# ---------------------------------------------------------------------------
# Running the drafters
# ---------------------------------------------------------------------------

def evaluate_offline(samples, args):
    """The offline drafter is deterministic (same text in, same draft out), so 1 run is enough."""
    runs = args.runs or 1
    label = clean_label(args.label or "offline")
    rows = []
    for run in range(1, runs + 1):
        for sample in samples:
            started = time.perf_counter()
            draft = offline_draft_text(sample.get("experience"), sample.get("project_idea"))
            seconds = time.perf_counter() - started
            rows.append(result_row(sample, run, draft, "offline", seconds, model_flag=None, log=None))
    meta = make_meta(label, "offline", "", "", runs, len(samples), args.labelled, extra_body={})
    return meta, rows


def evaluate_model(samples, args):
    """Run the model drafter `runs` times on every sample, without the cache."""
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))

    from brasswork.llm_drafter import PROMPT_VERSION, LLMDrafter, read_settings
    from brasswork.rules import load_rules

    settings, missing = read_settings()
    if missing:
        print(f"{', '.join(missing)} not set. Set them (or use --offline).", file=sys.stderr)
        return None, None

    runs = args.runs or 3
    calls = runs * len(samples)
    minutes = calls * (ESTIMATED_SECONDS_PER_CALL + settings["min_interval"]) / 60
    print(f"Model {settings['model']}: {runs} run(s) x {len(samples)} samples = {calls} calls "
          f"(retries may add more), roughly {minutes:.0f} minutes.")
    if not args.yes and not confirm("Start? [y/N] "):
        print("Not started.")
        return None, None

    areas_path = Path(args.areas) if args.areas else Path(args.labelled).parent / "areas.json"
    rules = load_rules(areas_path)
    drafter = LLMDrafter(settings, rules, cache_dir=None, use_cache=False)

    label = clean_label(args.label or settings["model"])
    rows = []
    for run in range(1, runs + 1):
        for index, sample in enumerate(samples, start=1):
            inputs = {"experience": sample.get("experience"), "project_idea": sample.get("project_idea"),
                      "notes": "", "requested_areas": []}
            started = time.perf_counter()
            draft = drafter.draft_text(inputs, application_id=sample["sample_id"])
            seconds = time.perf_counter() - started
            log = draft.get("log") or {}
            row = result_row(sample, run, draft, draft.get("drafted_by", "offline"), seconds,
                             model_flag=draft.get("model_needs_review"), log=log)
            rows.append(row)
            status = "ok" if row["drafted_by"] == "llm" else f"FALLBACK ({row['error'][:60]})"
            print(f"  run {run} sample {index}/{len(samples)} {sample['sample_id']}: {status}", file=sys.stderr)

    meta = make_meta(label, "llm", settings["model"], PROMPT_VERSION, runs, len(samples), args.labelled,
                     extra_body=settings["extra_body"])
    return meta, rows


def result_row(sample, run, draft, drafted_by, seconds, model_flag, log):
    """One saved result: what was expected, what was drafted, and timing."""
    log = log or {}
    return {
        "type": "result",
        "run": run,
        "sample_id": sample["sample_id"],
        "experience": sample.get("experience") or "",
        "project_idea": sample.get("project_idea") or "",
        "expected_tags": sorted(sample.get("expected_tags") or []),
        "expected_needs_review": bool(sample.get("expected_needs_review")),
        "predicted_tags": sorted(draft["tags"]),
        "final_needs_review": bool(draft["needs_review"]),
        "model_needs_review": model_flag,  # the model's own flag; None offline or after a fallback
        "review_reasons": draft["review_reasons"],
        "evidence": draft.get("evidence", []),   # kept so wrong tags can be traced to the quoted words
        "summary": draft.get("summary", ""),
        "drafted_by": drafted_by,
        "draft_seconds": round(seconds, 6),           # wall time for the whole draft, incl. retries
        "call_seconds": log.get("latency_seconds"),   # time of the successful model call
        "calls": log.get("calls", 0),
        "prompt_tokens": log.get("prompt_tokens"),
        "completion_tokens": log.get("completion_tokens"),
        "error": log.get("error", ""),
    }


def make_meta(label, mode, model, prompt_version, runs, samples, labelled_path, extra_body):
    return {
        "type": "meta",
        "label": label,
        "mode": mode,
        "model": model,
        "prompt_version": prompt_version,
        "extra_body": extra_body,
        "runs": runs,
        "samples": samples,
        "labelled_file": str(labelled_path),
        "date": datetime.now().isoformat(timespec="seconds"),
        "git_commit": git_commit(),
    }


def confirm(question):
    """Ask yes/no on the terminal. Without a terminal, the answer is no (use --yes)."""
    if not sys.stdin.isatty():
        print("No terminal to ask on; pass --yes to confirm.", file=sys.stderr)
        return False
    return input(question).strip().lower() in ("y", "yes")


def git_commit():
    """Short commit id, with "-dirty" if there are uncommitted changes. "" outside git."""
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True).stdout.strip()
        return commit + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return ""


def clean_label(name):
    """A label that is safe as a file name."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "unnamed"


# ---------------------------------------------------------------------------
# Saving and loading raw results
# ---------------------------------------------------------------------------

def save_results(path, meta, rows):
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(meta, ensure_ascii=False) + "\n")
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_all_results(runs_dir):
    """{label: {"meta": ..., "rows": [...]}} for every saved file, offline first."""
    results = {}
    for path in sorted(runs_dir.glob("*.jsonl")):
        lines = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
        meta = next((l for l in lines if l.get("type") == "meta"), None)
        if meta:
            results[meta["label"]] = {"meta": meta, "rows": [l for l in lines if l.get("type") == "result"]}
    return dict(sorted(results.items(), key=lambda item: (item[1]["meta"]["mode"] != "offline", item[0])))


# ---------------------------------------------------------------------------
# Computing everything for one result set
# ---------------------------------------------------------------------------

def summarise(result):
    """All numbers for one label. Fallback drafts are errors: kept out of the quality scores."""
    meta, rows = result["meta"], result["rows"]
    is_model = meta["mode"] == "llm"
    scored = [r for r in rows if not is_model or r["drafted_by"] == "llm"]
    fallbacks = [r for r in rows if is_model and r["drafted_by"] != "llm"]

    tags = metrics.tag_metrics([(r["expected_tags"], r["predicted_tags"]) for r in scored])
    final_flag = metrics.binary_metrics([(r["expected_needs_review"], r["final_needs_review"]) for r in scored])
    raw_flag = (metrics.binary_metrics([(r["expected_needs_review"], r["model_needs_review"]) for r in scored])
                if is_model else None)

    exact_by_run = {}
    for run in sorted({r["run"] for r in scored}):
        run_rows = [r for r in scored if r["run"] == run]
        exact = metrics.tag_metrics([(r["expected_tags"], r["predicted_tags"]) for r in run_rows])["exact_match"]
        exact_by_run[run] = (exact, len(run_rows))

    outputs = {}
    for r in scored:
        outputs.setdefault(r["sample_id"], []).append(
            (tuple(r["predicted_tags"]), r["final_needs_review"], r["model_needs_review"]))
    # Stability needs at least two runs of the same sample to compare. Samples with
    # fewer scored runs (e.g. the others fell back) can't show variation, so they are left out.
    comparable = {sid: outs for sid, outs in outputs.items() if len(outs) >= 2}
    stable = metrics.stability(comparable)
    stable["samples_compared"] = len(comparable)

    timing_key = "call_seconds" if is_model else "draft_seconds"
    latency = metrics.latency_stats([r[timing_key] for r in scored if r[timing_key] is not None])
    prompt_tokens = [r["prompt_tokens"] for r in scored if r["prompt_tokens"] is not None]
    completion_tokens = [r["completion_tokens"] for r in scored if r["completion_tokens"] is not None]
    extra_calls = sum(max(r["calls"] - 1, 0) for r in rows) if is_model else 0

    return {
        "meta": meta, "rows": rows, "scored": scored, "fallbacks": fallbacks, "is_model": is_model,
        "tags": tags, "final_flag": final_flag, "raw_flag": raw_flag, "exact_by_run": exact_by_run,
        "stability": stable, "latency": latency, "extra_calls": extra_calls,
        "mean_prompt_tokens": sum(prompt_tokens) / len(prompt_tokens) if prompt_tokens else None,
        "mean_completion_tokens": sum(completion_tokens) / len(completion_tokens) if completion_tokens else None,
    }


def failing_cases(summary):
    """Samples wrong in at least one run: tags differ, or the final review flag differs."""
    by_sample = {}
    for r in summary["scored"]:
        wrong = set(r["predicted_tags"]) != set(r["expected_tags"]) or r["final_needs_review"] != r["expected_needs_review"]
        entry = by_sample.setdefault(r["sample_id"], {"row": r, "failed_runs": [], "predicted": [], "flags": []})
        if wrong:
            entry["failed_runs"].append(r["run"])
        if r["predicted_tags"] not in entry["predicted"]:
            entry["predicted"].append(r["predicted_tags"])
        flag = (r["final_needs_review"], r["model_needs_review"])
        if flag not in entry["flags"]:
            entry["flags"].append(flag)
    return {sid: e for sid, e in by_sample.items() if e["failed_runs"]}


def label_notes(rows):
    """Observations where a staff label looks inconsistent with similar samples.

    Two simple checks, phrased as observations. Scores still use the labels as given.
      1. A keyword gives tag T in other samples whose label HAS T, but this sample's
         label lacks T (same word, different label).
      2. The label has tags, but the text looks non-English, so the label relies on
         reading another language.
    """
    samples = {}
    for r in rows:  # one entry per sample (the text and labels are the same in every run)
        samples.setdefault(r["sample_id"], r)

    def keywords_by_tag(r):
        found = {}
        for field in ("experience", "project_idea"):
            for tag, start, end in keyword_matches(r[field]):
                word = r[field][start:end].lower().rstrip("s")  # "sensors" and "sensor" count as one word
                found.setdefault(tag, set()).add(word)
        return found

    offline_tags = {sid: set(offline_draft_text(r["experience"], r["project_idea"])["tags"]) for sid, r in samples.items()}
    words = {sid: keywords_by_tag(r) for sid, r in samples.items()}

    notes = []
    for sid, r in samples.items():
        for tag in sorted(offline_tags[sid] - set(r["expected_tags"])):
            for word in sorted(words[sid].get(tag, set())):
                others = [other for other, o in samples.items()
                          if other != sid and tag in o["expected_tags"] and tag in offline_tags[other]
                          and word in words[other].get(tag, set())]
                if others:
                    notes.append(f"{sid}: the word \"{word}\" goes with the tag `{tag}` in "
                                 f"{', '.join(others)}, but {sid} is not labelled `{tag}`.")
        draft = offline_draft_text(r["experience"], r["project_idea"])
        if r["expected_tags"] and any("language other than English" in x for x in draft["review_reasons"]):
            notes.append(f"{sid}: labelled {', '.join('`' + t + '`' for t in r['expected_tags'])} but the text looks "
                         "non-English, so the label relies on reading another language.")
    return notes


# ---------------------------------------------------------------------------
# Writing eval.md
# ---------------------------------------------------------------------------

def render_report(results):
    summaries = {label: summarise(result) for label, result in results.items()}
    all_rows = [r for s in summaries.values() for r in s["rows"]]
    lines = [
        "# Evaluation of the drafting step",
        "",
        f"Generated by `python -m brasswork.eval` on {datetime.now().isoformat(timespec='seconds')} "
        f"(commit `{git_commit() or 'n/a'}`). Every number below is computed by the script from the raw "
        "results in `eval_runs/`.",
        "",
        "What is measured: the text drafter alone (tags and `needs_review` from the applicant's own words), "
        "against the staff labels in the labelled sample. Rule checks are not part of this. "
        "Model drafts that fell back to the offline drafter are counted as errors and kept out of the quality scores.",
        "",
    ]
    if len(summaries) > 1:
        lines += render_comparison(summaries)
    for label, summary in summaries.items():
        lines += render_label(label, summary)
    lines += ["## Notes on the labels", ""]
    notes = label_notes(all_rows) if all_rows else []
    if notes:
        lines += ["Observations only: all scores above use the staff labels exactly as given.", ""]
        lines += [f"- {note}" for note in notes]
    else:
        lines.append("No inconsistent-looking labels found by the automatic checks.")
    lines.append("")
    return "\n".join(lines)


def render_comparison(summaries):
    lines = ["## Comparison", "",
             "| Label | Drafted by | Model | Runs x samples | Tag exact match | Tag micro F1 | needs_review accuracy (final) "
             "| needs_review accuracy (model alone) | Fully stable samples | Median latency | Fallbacks |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for label, s in summaries.items():
        m = s["meta"]
        lines.append(
            f"| {label} | {m['mode']} | {m['model'] or '-'} | {m['runs']} x {m['samples']} | {pct(s['tags']['exact_match'])} "
            f"| {num(s['tags']['micro']['f1'])} | {pct(s['final_flag']['accuracy'])} "
            f"| {pct(s['raw_flag']['accuracy']) if s['raw_flag'] else 'n/a'} | {stability_cell(s)} "
            f"| {secs(s['latency']['median'])} | {len(s['fallbacks'])} of {len(s['rows'])} |")
    lines.append("")
    lines += render_same_samples(summaries)
    return lines


def stability_cell(s):
    st = s["stability"]
    if s["meta"]["runs"] < 2:
        return "n/a (1 run)"
    if st["samples_compared"] == 0:
        return "not measurable"
    return f"{pct(st['stable_share'])} of {st['samples_compared']}"


def render_same_samples(summaries):
    """Like-for-like: score the offline drafter on exactly the samples each model was scored on.

    A model with fallbacks is only scored on the samples that worked, which may be the
    easy ones; comparing that with offline on all samples would be unfair.
    """
    offline = next((s for s in summaries.values() if not s["is_model"]), None)
    models = {label: s for label, s in summaries.items() if s["is_model"]}
    if offline is None or not models:
        return []
    lines = ["### Same samples only", "",
             "Each model compared with the offline drafter on exactly the samples where the model produced a draft.", "",
             "| Model | Samples | Model exact match | Offline exact match | Model micro F1 | Offline micro F1 "
             "| Model needs_review accuracy | Offline needs_review accuracy | Expected needs_review = true among them |",
             "|---|---|---|---|---|---|---|---|---|"]
    for label, s in models.items():
        ids = {r["sample_id"] for r in s["scored"]}
        off_rows = [r for r in offline["scored"] if r["sample_id"] in ids]
        off_tags = metrics.tag_metrics([(r["expected_tags"], r["predicted_tags"]) for r in off_rows])
        off_flag = metrics.binary_metrics([(r["expected_needs_review"], r["final_needs_review"]) for r in off_rows])
        positives = sum(1 for r in off_rows if r["expected_needs_review"])
        lines.append(f"| {label} | {len(ids)} ({', '.join(sorted(ids))}) | {pct(s['tags']['exact_match'])} "
                     f"| {pct(off_tags['exact_match'])} | {num(s['tags']['micro']['f1'])} | {num(off_tags['micro']['f1'])} "
                     f"| {pct(s['final_flag']['accuracy'])} | {pct(off_flag['accuracy'])} | {positives} |")
    return lines + [""]


def render_label(label, s):
    m = s["meta"]
    lines = [f"## Results: {label}", "",
             "| | |", "|---|---|",
             f"| Date | {m['date']} |",
             f"| Drafted by | {m['mode']} |",
             f"| Model | {m['model'] or '- (keyword rules)'} |",
             f"| Extra request options | {json.dumps(m['extra_body']) if m['extra_body'] else '-'} |",
             f"| Prompt version | {m['prompt_version'] or '-'} |",
             f"| Git commit | `{m['git_commit'] or 'n/a'}` |",
             f"| Runs | {m['runs']} |",
             f"| Samples | {m['samples']} (`{m['labelled_file']}`) |",
             f"| Drafts scored | {len(s['scored'])} of {len(s['rows'])} ({len(s['fallbacks'])} fallbacks counted as errors) |",
             ""]

    # Tags
    t = s["tags"]
    lines += ["### Tags", "",
              f"- Exact match (predicted set = expected set): **{pct(t['exact_match'])}**"
              + (" (per run: " + ", ".join(f"run {run} {pct(v)} of {n}" for run, (v, n) in s["exact_by_run"].items()) + ")"
                 if s["meta"]["runs"] > 1 else ""),
              f"- Micro precision {num(t['micro']['precision'])}, recall {num(t['micro']['recall'])}, "
              f"F1 **{num(t['micro']['f1'])}** (tp {t['micro']['tp']}, fp {t['micro']['fp']}, fn {t['micro']['fn']})",
              "", "| Tag | Support | TP | FP | FN | Precision | Recall | F1 |", "|---|---|---|---|---|---|---|---|"]
    for tag in ALLOWED_TAGS:
        c = t["per_tag"][tag]
        lines.append(f"| {tag} | {c['support']} | {c['tp']} | {c['fp']} | {c['fn']} | {num(c['precision'])} "
                     f"| {num(c['recall'])} | {num(c['f1'])} |")
    lines.append("")

    # needs_review
    lines += ["### needs_review", "",
              "\"Final\" is what the pipeline outputs: the model's flag OR the offline text flags OR problems found "
              "in the model's reply. \"Model alone\" is the model's own flag, to show what the safety net adds.", "",
              "| Flag | Accuracy | Precision (true) | Recall (true) | TP | FP | FN | TN |", "|---|---|---|---|---|---|---|---|"]
    for name, b in [("Final", s["final_flag"]), ("Model alone", s["raw_flag"])]:
        if b is None:
            lines.append(f"| {name} | n/a (offline: no model) | | | | | | |")
        else:
            lines.append(f"| {name} | {pct(b['accuracy'])} | {num(b['precision'])} | {num(b['recall'])} "
                         f"| {b['tp']} | {b['fp']} | {b['fn']} | {b['tn']} |")
    lines.append("")

    # Failing cases
    failing = failing_cases(s)
    lines += ["### Failing cases", ""]
    if failing:
        lines += ["| Sample | Expected tags | Predicted tags | Expected review | Predicted review (final / model) | Text | Failed in runs |",
                  "|---|---|---|---|---|---|---|"]
        for sid, e in failing.items():
            r = e["row"]
            predicted = " or ".join(tag_list(p) for p in e["predicted"])
            flags = " or ".join(f"{f[0]} / {'-' if f[1] is None else f[1]}" for f in e["flags"])
            text = cell((r["experience"] + " | " + r["project_idea"])[:90])
            lines.append(f"| {sid} | {tag_list(r['expected_tags'])} | {predicted} | {r['expected_needs_review']} "
                         f"| {flags} | {text} | {', '.join(map(str, e['failed_runs']))} of {s['meta']['runs']} |")
    else:
        lines.append("None.")
    if s["fallbacks"]:
        lines += ["", "Fallbacks (model gave no usable draft; counted as errors):", ""]
        lines += [f"- run {r['run']} {r['sample_id']}: {cell(r['error'])}" for r in s["fallbacks"]]
    lines.append("")

    # Stability
    st = s["stability"]
    lines += ["### Run-to-run variation", ""]
    if s["meta"]["runs"] < 2:
        reason = ("the offline drafter is deterministic: the same text always gives the same draft"
                  if not s["is_model"] else "only one run was made")
        lines.append(f"Only {s['meta']['runs']} run, because {reason}. Stability is 100% by construction, not measured.")
    elif st["samples_compared"] == 0:
        lines.append("Not measurable: no sample has two or more successful runs to compare "
                     "(the other runs fell back to the offline drafter).")
    else:
        lines.append(f"Samples with identical tags and flags in every successful run: **{pct(st['stable_share'])}** "
                     f"of the {st['samples_compared']} samples with two or more successful runs.")
        if st["unstable"]:
            lines += ["", "| Sample | Different outputs seen (tags; final review; model review) |", "|---|---|"]
            for sid, outputs in st["unstable"].items():
                shown = " vs ".join(f"{tag_list(list(o[0]))}; {o[1]}; {o[2]}" for o in outputs)
                lines.append(f"| {sid} | {shown} |")
    lines.append("")

    # Latency and tokens
    lat = s["latency"]
    what = "successful model call" if s["is_model"] else "offline draft"
    lines += ["### Latency and cost", "",
              f"Time per {what} ({lat['count']} drafts): mean {secs(lat['mean'])}, median {secs(lat['median'])}, "
              f"p95 {secs(lat['p95'])}, min {secs(lat['min'])}, max {secs(lat['max'])}."]
    if s["is_model"]:
        lines += ["",
                  f"- Extra calls (retries and JSON repairs): {s['extra_calls']}",
                  f"- Fallbacks to the offline drafter: {len(s['fallbacks'])} of {len(s['rows'])} drafts",
                  f"- Mean tokens per draft: input {num(s['mean_prompt_tokens'], 0)}, output {num(s['mean_completion_tokens'], 0)}"]
    lines.append("")
    return lines


# --- formatting helpers ------------------------------------------------------

def pct(value):
    return "n/a" if value is None else f"{100 * value:.1f}%"


def num(value, digits=3):
    return "n/a" if value is None else f"{value:.{digits}f}"


def secs(value):
    if value is None:
        return "n/a"
    return f"{value * 1000:.2f} ms" if value < 1 else f"{value:.2f} s"


def tag_list(tags):
    return ", ".join(tags) if tags else "(none)"


def cell(text):
    """Make text safe inside a markdown table cell."""
    return " ".join(str(text).split()).replace("|", "\\|")


if __name__ == "__main__":
    main()
