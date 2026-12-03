"""Command line entry point: python -m brasswork --input data --output output [--offline]

Steps:
  1. load and validate applications.jsonl  -> rejected.csv
  2. find repeat applicants                -> superseded.csv
  3. check rules from areas.json           -> rule_checks.csv
  4. draft a note per current application  -> drafts.jsonl

With --offline nothing touches the network and no key is needed. Without it, the
model is used if LLM_BASE_URL, LLM_MODEL and LLM_API_KEY are set (environment
variables, or a .env file in the folder you run from); otherwise it drafts offline.
"""

import argparse
import json
import sys
import time
from pathlib import Path

from brasswork.drafts import build_draft, error_draft, evidence_fields, text_inputs
from brasswork.loader import load_applications
from brasswork.offline_drafter import draft_text
from brasswork.outputs import write_csv
from brasswork.repeats import find_superseded
from brasswork.rules import check_all, load_rules
from brasswork.schema import evidence_problems, validate_draft


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m brasswork", description="Brasswork application review pipeline.")
    parser.add_argument("--input", required=True, help="folder with applications.jsonl and areas.json")
    parser.add_argument("--output", required=True, help="folder to write the output files to (created if missing)")
    parser.add_argument("--offline", action="store_true", help="draft without a model: no network, no key")
    parser.add_argument("--limit", type=int, default=None,
                        help="draft at most N applications with the model; the rest offline (cheap testing)")
    parser.add_argument("--only", default="",
                        help="comma-separated application ids to draft with the model; the rest offline")
    parser.add_argument("--no-cache", action="store_true", help="ignore cached model replies and call the model again")
    args = parser.parse_args(argv)

    started = time.perf_counter()
    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load and validate
    applications, rejected = load_applications(input_dir / "applications.jsonl")
    write_csv(output_dir / "rejected.csv", ["line_number", "application_id", "reason"], rejected)

    # 2. Repeat applicants
    current, superseded = find_superseded(applications)
    write_csv(output_dir / "superseded.csv", ["application_id", "replaced_by"], superseded)

    # 3. Rule checks
    rules = load_rules(input_dir / "areas.json")
    rule_rows = check_all(current, rules)
    write_csv(output_dir / "rule_checks.csv", ["application_id", "area_id", "check", "result", "detail"], rule_rows)

    # 4. Drafts, in the same order as the applications file
    drafter = make_llm_drafter(args, rules, output_dir)
    only_ids = {part.strip() for part in args.only.split(",") if part.strip()}
    rows_by_app = {}
    for row in rule_rows:
        rows_by_app.setdefault(row["application_id"], []).append(row)

    drafts = []
    model_drafts_started = 0
    for app in current:
        app_id = app["application_id"]
        use_model = (
            drafter is not None
            and (not only_ids or app_id in only_ids)
            and (args.limit is None or model_drafts_started < args.limit)
        )
        if use_model:
            model_drafts_started += 1
        draft = draft_one(app, rows_by_app.get(app_id, []), rules, drafter if use_model else None)
        if use_model:
            print(f"  model draft {model_drafts_started}: {app_id} -> {draft['drafted_by']}", file=sys.stderr)
        drafts.append(draft)
    write_jsonl(output_dir / "drafts.jsonl", drafts)
    by_llm = sum(1 for d in drafts if d["drafted_by"] == "llm")

    seconds = time.perf_counter() - started
    print(f"Lines read:   {len(applications) + len(rejected)}")
    print(f"Rejected:     {len(rejected)}")
    print(f"Superseded:   {len(superseded)}")
    print(f"Current:      {len(current)}")
    print(f"Rule rows:    {len(rule_rows)} (judged on {rules['as_of']}, slots in {rules['slot_timezone']})")
    print(f"Drafts:       {len(drafts)} ({by_llm} by the model, {len(drafts) - by_llm} offline)")
    print(f"Time taken:   {seconds:.2f} s")
    print(f"Output in:    {output_dir}")


def make_llm_drafter(args, rules, output_dir):
    """Return an LLMDrafter, or None to draft offline.

    With --offline we return None straight away: no .env is read and the
    llm_drafter module (and so the openai client) is never imported.
    """
    if args.offline:
        return None

    from dotenv import find_dotenv, load_dotenv  # only needed for the model path
    load_dotenv(find_dotenv(usecwd=True))  # real environment variables win over .env

    from brasswork.llm_drafter import LLMDrafter, read_settings
    settings, missing = read_settings()
    if missing:
        print(f"Note: {', '.join(missing)} not set, so drafting offline. "
              "Pass --offline to draft offline on purpose.", file=sys.stderr)
        return None

    log_path = output_dir / "llm_calls.jsonl"
    log_path.unlink(missing_ok=True)  # a fresh log for each run
    print(f"Drafting with model {settings['model']} at {settings['base_url']}", file=sys.stderr)
    return LLMDrafter(settings, rules, cache_dir=output_dir / ".cache" / "llm",
                      use_cache=not args.no_cache, log_path=log_path)


def draft_one(app, rule_rows, rules, drafter=None):
    """Draft one application, with the model if a drafter is given, else offline.

    Any error becomes a placeholder draft instead of stopping the run.
    """
    app_id = app["application_id"]
    try:
        inputs = text_inputs(app)
        if drafter is not None:
            text_draft = drafter.draft_text(inputs, application_id=app_id)
        else:
            text_draft = draft_text(inputs["experience"], inputs["project_idea"], inputs["notes"], inputs["requested_areas"])

        drafted_by = text_draft.get("drafted_by", "offline")
        model = drafter.settings["model"] if drafted_by == "llm" else ""
        draft = build_draft(app, rule_rows, rules, text_draft, drafted_by=drafted_by, model=model)

        problems = validate_draft(draft) + evidence_problems(draft["evidence"], evidence_fields(app))
        if problems:
            raise ValueError("; ".join(problems))
        return draft
    except Exception as error:  # one bad application must not stop the others
        print(f"Warning: drafting failed for {app_id}: {error}", file=sys.stderr)
        return error_draft(app_id, type(error).__name__)


def write_jsonl(path, records):
    """One JSON object per line, in the given order. Non-English text is kept as it is."""
    with open(path, "w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
