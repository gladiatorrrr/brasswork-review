"""Tests for the metric functions (tiny inputs with known answers) and the eval report."""

import json

import pytest

from brasswork import eval as evaluation
from brasswork.metrics import binary_metrics, f1_score, latency_stats, stability, tag_metrics


# --- metric functions ------------------------------------------------------------

def test_tag_metrics_known_values():
    pairs = [
        (["electronics"], ["electronics"]),            # exact
        (["electronics", "repair"], ["electronics"]),  # misses repair
        (["software"], ["software", "electronics"]),   # extra electronics
        ([], []),                                      # exact (both empty)
    ]
    m = tag_metrics(pairs)
    assert m["exact_match"] == 0.5
    assert (m["micro"]["tp"], m["micro"]["fp"], m["micro"]["fn"]) == (3, 1, 1)
    assert m["micro"]["precision"] == 0.75 and m["micro"]["recall"] == 0.75 and m["micro"]["f1"] == 0.75
    elec = m["per_tag"]["electronics"]
    assert (elec["support"], elec["tp"], elec["fp"], elec["fn"]) == (2, 2, 1, 0)
    assert elec["precision"] == pytest.approx(2 / 3) and elec["recall"] == 1.0
    repair = m["per_tag"]["repair"]
    assert repair["recall"] == 0.0 and repair["precision"] is None  # never predicted: precision undefined


def test_tag_order_does_not_matter():
    assert tag_metrics([(["a_tag", "b_tag"], ["b_tag", "a_tag"])])["exact_match"] == 1.0


def test_unused_tag_has_undefined_scores_not_zero():
    m = tag_metrics([(["woodworking"], ["woodworking"])])
    assert m["per_tag"]["laser_cutting"]["support"] == 0
    assert m["per_tag"]["laser_cutting"]["f1"] is None


def test_f1_edge_cases():
    assert f1_score(None, 1.0) is None
    assert f1_score(0.0, 0.0) == 0.0
    assert f1_score(0.5, 1.0) == pytest.approx(2 / 3)


def test_binary_metrics_known_values():
    pairs = [(True, True), (True, False), (False, True), (False, False), (False, False)]
    m = binary_metrics(pairs)
    assert (m["tp"], m["fn"], m["fp"], m["tn"]) == (1, 1, 1, 2)
    assert m["accuracy"] == 0.6 and m["precision"] == 0.5 and m["recall"] == 0.5


def test_binary_metrics_none_counts_as_false():
    # The model's own flag is None after a fallback; such rows are excluded upstream,
    # but if one slips in it must not count as a "true".
    assert binary_metrics([(True, None)])["fn"] == 1


def test_latency_stats_known_values():
    s = latency_stats([4, 1, 3, 2])
    assert s["mean"] == 2.5 and s["median"] == 2.5 and s["min"] == 1 and s["max"] == 4
    assert s["p95"] == 4  # nearest rank: ceil(0.95 * 4) = 4th value
    assert latency_stats([5, 1, 3])["median"] == 3
    assert latency_stats(list(range(1, 21)))["p95"] == 19  # ceil(0.95 * 20) = 19th value
    assert latency_stats([])["mean"] is None


def test_stability_known_values():
    s = stability({"S1": ["a", "a", "a"], "S2": ["a", "b", "a"], "S3": ["c"]})
    assert s["stable_share"] == pytest.approx(2 / 3)
    assert s["unstable"] == {"S2": ["a", "b"]}


# --- the eval script -------------------------------------------------------------

def write_samples(tmp_path):
    samples = [
        {"sample_id": "T1", "experience": "I solder kits.", "project_idea": "An LED lamp.",
         "expected_tags": ["electronics"], "expected_needs_review": False},
        {"sample_id": "T2", "experience": "", "project_idea": "", "expected_tags": [], "expected_needs_review": True},
        {"sample_id": "T3", "experience": "I write Python scripts.", "project_idea": "A sensor dashboard.",
         "expected_tags": ["software"], "expected_needs_review": False},
    ]
    path = tmp_path / "labelled.jsonl"
    path.write_text("\n".join(json.dumps(s) for s in samples) + "\n", encoding="utf-8")
    return path


def test_offline_eval_writes_raw_results_and_report(tmp_path, monkeypatch):
    for name in ["LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"]:
        monkeypatch.delenv(name, raising=False)
    out = tmp_path / "out"
    evaluation.main(["--labelled", str(write_samples(tmp_path)), "--output", str(out), "--offline"])

    lines = (out / "eval_runs" / "offline.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["type"] == "meta"
    assert len(lines) == 1 + 3  # meta + one row per sample (1 run)

    report = (out / "eval.md").read_text(encoding="utf-8")
    assert "Exact match (predicted set = expected set): **66.7%**" in report  # T3 gets an extra tag
    assert "| T3 |" in report and "deterministic" in report


def fake_rows(drafted_by_per_run):
    rows = []
    for run, drafted_by in enumerate(drafted_by_per_run, start=1):
        rows.append({"type": "result", "run": run, "sample_id": "T1", "experience": "x", "project_idea": "",
                     "expected_tags": ["electronics"], "expected_needs_review": False,
                     "predicted_tags": ["electronics"] if run == 1 else ["electronics", "repair"],
                     "final_needs_review": drafted_by != "llm", "model_needs_review": False if drafted_by == "llm" else None,
                     "review_reasons": [], "drafted_by": drafted_by, "draft_seconds": 2.0,
                     "call_seconds": 1.5 if drafted_by == "llm" else None, "calls": 1 if drafted_by == "llm" else 3,
                     "prompt_tokens": 600, "completion_tokens": 200, "error": "" if drafted_by == "llm" else "HTTP 503"})
    return rows


def meta(label, mode, runs):
    return {"type": "meta", "label": label, "mode": mode, "model": "m" if mode == "llm" else "", "prompt_version": "v1",
            "extra_body": {}, "runs": runs, "samples": 1, "labelled_file": "x", "date": "d", "git_commit": "c"}


def test_fallbacks_are_errors_not_scored():
    summary = evaluation.summarise({"meta": meta("model", "llm", 3), "rows": fake_rows(["llm", "llm", "offline"])})
    assert len(summary["scored"]) == 2 and len(summary["fallbacks"]) == 1
    assert summary["extra_calls"] == 2  # the fallback made 3 calls
    assert summary["stability"]["stable_share"] == 0.0  # run 1 and run 2 differ
    assert summary["stability"]["samples_compared"] == 1


def test_report_compares_several_labels(tmp_path):
    runs_dir = tmp_path / "eval_runs"
    runs_dir.mkdir()
    evaluation.save_results(runs_dir / "offline.jsonl", meta("offline", "offline", 1), fake_rows(["offline"]))
    evaluation.save_results(runs_dir / "model.jsonl", meta("model", "llm", 3), fake_rows(["llm", "llm", "offline"]))
    report = evaluation.render_report(evaluation.load_all_results(runs_dir))
    assert "## Comparison" in report
    assert report.index("| offline |") < report.index("| model |")  # offline listed first
    assert "Fallbacks (model gave no usable draft; counted as errors)" in report


def test_model_eval_asks_before_calling(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_BASE_URL", "http://test/v1")
    monkeypatch.setenv("LLM_MODEL", "fake")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setattr(evaluation, "confirm", lambda question: False)
    evaluation.main(["--labelled", str(write_samples(tmp_path)), "--output", str(tmp_path / "out"), "--runs", "2"])
    printed = capsys.readouterr().out
    assert "2 run(s) x 3 samples = 6 calls" in printed and "Not started." in printed
    assert not (tmp_path / "out" / "eval_runs" / "fake.jsonl").exists()


def test_model_eval_never_uses_the_cache(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import openai

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_BASE_URL", "http://test/v1")
    monkeypatch.setenv("LLM_MODEL", "fake")
    monkeypatch.setenv("LLM_API_KEY", "k")
    reply_text = json.dumps({"tags": [], "summary": "Note.", "suggested_areas": [], "evidence": [],
                             "questions_for_staff": [], "needs_review": False, "review_reasons": []})
    calls = []

    def create(**request):
        calls.append(request)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply_text))], usage=None)

    monkeypatch.setattr(openai, "OpenAI", lambda **kw: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    labelled = write_samples(tmp_path)
    (tmp_path / "areas.json").write_text(json.dumps({"as_of": "2026-12-01", "slot_timezone": "Asia/Kolkata", "areas": []}))
    evaluation.main(["--labelled", str(labelled), "--output", str(tmp_path / "out"), "--runs", "2", "--yes"])
    assert len(calls) == 6  # 2 runs x 3 samples: the second run did not reuse anything


def test_stability_is_not_measurable_without_two_successful_runs():
    summary = evaluation.summarise({"meta": meta("model", "llm", 3), "rows": fake_rows(["llm", "offline", "offline"])})
    assert summary["stability"]["samples_compared"] == 0 and summary["stability"]["stable_share"] is None
    report = evaluation.render_label("model", summary)
    assert any("Not measurable" in line for line in report)


def test_same_samples_table_scores_offline_on_the_model_samples(tmp_path):
    runs_dir = tmp_path / "eval_runs"
    runs_dir.mkdir()
    offline_rows = fake_rows(["offline"])
    other = dict(offline_rows[0], sample_id="T2", predicted_tags=[])  # a sample the model never drafted
    evaluation.save_results(runs_dir / "offline.jsonl", meta("offline", "offline", 1), offline_rows + [other])
    evaluation.save_results(runs_dir / "model.jsonl", meta("model", "llm", 3), fake_rows(["llm", "offline", "offline"]))
    report = evaluation.render_report(evaluation.load_all_results(runs_dir))
    assert "### Same samples only" in report
    assert "| model | 1 (T1) |" in report  # only T1, not T2
    assert "not measurable" in report
