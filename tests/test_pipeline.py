"""Tests for the application layer (drafts.py), the schema check, and the whole CLI run."""

import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from brasswork import __main__ as cli
from brasswork.drafts import build_draft, questions_for_staff, rule_review_reasons, suggested_areas
from brasswork.llm_drafter import REQUIRED_SETTINGS
from brasswork.offline_drafter import draft_text
from brasswork.schema import validate_draft

REPO = Path(__file__).resolve().parent.parent
DATA_DIR = REPO / "data"

RULES = {
    "areas": {
        "WOOD": {"area_id": "WOOD", "status": "open"},
        "ELEC": {"area_id": "ELEC", "status": "open"},
        "LASER": {"area_id": "LASER", "status": "closed", "closed_until": "2027-02-15"},
    }
}


def row(check, result, detail, area="WOOD"):
    return {"application_id": "APP-1", "area_id": area, "check": check, "result": result, "detail": detail}


# --- suggested_areas ---------------------------------------------------------

def test_suggested_areas_map_tags_and_note_requested_and_closed():
    app = {"requested_areas": ["WOOD"]}
    got = suggested_areas(["woodworking", "electronics", "laser_cutting", "repair", "software"], app, RULES)
    assert [s["area_id"] for s in got] == ["WOOD", "ELEC", "LASER"]  # software -> no area; repair joins ELEC
    assert "requested by the applicant" in got[0]["reason"]
    assert "not requested" in got[1]["reason"] and "electronics and repair" in got[1]["reason"]
    assert "closed until 2027-02-15" in got[2]["reason"]


def test_areas_missing_from_areas_json_are_not_suggested():
    assert suggested_areas(["metalwork"], {"requested_areas": []}, RULES) == []


# --- rule reasons and questions ----------------------------------------------

def test_rule_review_reasons_cover_unclear_age_fail_and_area_open_fail_only():
    rows = [
        row("area_open", "fail", "unknown area: ROBOTICS is not in areas.json", area="ROBOTICS"),
        row("age", "fail", "age 17; under 18, so needs a named guardian, but none is given"),
        row("induction", "fail", "IND-WOOD: none on record"),
        row("availability", "unclear", "time zone missing, so windows can't be compared"),
        row("availability", "fail", "no window overlaps an open slot"),
    ]
    reasons = rule_review_reasons(rows)
    assert len(reasons) == 3
    assert all(r.startswith("Rule check: ") for r in reasons)
    assert not any("induction" in r for r in reasons)


def test_questions_group_areas_with_the_same_problem():
    detail = "time zone missing, so windows can't be compared"
    rows = [row("availability", "unclear", detail, "WOOD"), row("availability", "unclear", detail, "ELEC")]
    assert questions_for_staff(rows, [], RULES) == [f"WOOD, ELEC: {detail}. Confirm the applicant's availability?"]


def test_question_for_stated_age_mismatch_and_unknown_area():
    rows = [
        row("age", "unclear", "stated age 19 but date of birth 2011-04-07 gives 15 on 2026-12-01"),
        row("area_open", "fail", "unknown area: ROBOTICS is not in areas.json", area="ROBOTICS"),
    ]
    questions = questions_for_staff(rows, [], RULES)
    assert questions[0].endswith("Which is correct?")
    assert "not a known area" in questions[1]


def test_text_question_becomes_a_staff_question():
    assert questions_for_staff([], ["Text asks staff a question"], RULES) == [
        "The applicant asks a question in their text. Who should reply?"
    ]


# --- full draft and schema ---------------------------------------------------

def make_draft(rows=()):
    app = {"application_id": "APP-1", "requested_areas": ["WOOD"], "experience": "I build shelves.", "project_idea": ""}
    return build_draft(app, list(rows), RULES, draft_text("I build shelves.", ""), "offline", "")


def test_built_draft_matches_the_schema_exactly():
    draft = make_draft()
    assert validate_draft(draft) == []
    assert list(draft) == ["application_id", "tags", "summary", "suggested_areas", "evidence",
                           "questions_for_staff", "needs_review", "review_reasons", "drafted_by", "model"]


def test_rule_reasons_make_a_clean_text_need_review():
    draft = make_draft([row("age", "unclear", "date of birth missing")])
    assert draft["needs_review"] is True and draft["review_reasons"][0].startswith("Rule check: ")


@pytest.mark.parametrize("change, expected", [
    (lambda d: d.pop("model"), "missing fields"),
    (lambda d: d.update(extra=1), "unexpected fields"),
    (lambda d: d.update(needs_review="yes"), "needs_review must be bool"),
    (lambda d: d.update(tags=["pottery"]), "not in the allowed list"),
    (lambda d: d.update(evidence=[{"field": "experience"}]), "evidence item"),
    (lambda d: d.update(review_reasons=["x"], needs_review=False), "needs_review is false"),
])
def test_schema_check_catches_problems(change, expected):
    draft = make_draft()
    change(draft)
    assert any(expected in problem for problem in validate_draft(draft))


# --- the whole CLI -------------------------------------------------------------

def run_cli(tmp_path, monkeypatch, input_dir=DATA_DIR):
    for name in REQUIRED_SETTINGS:
        monkeypatch.delenv(name, raising=False)
    out = tmp_path / "out" / "nested"  # output folder does not exist yet
    cli.main(["--input", str(input_dir), "--output", str(out), "--offline"])
    return out


def test_offline_run_writes_every_file_without_network(tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("offline mode tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)

    out = run_cli(tmp_path, monkeypatch)
    for name in ["rejected.csv", "superseded.csv", "rule_checks.csv", "drafts.jsonl"]:
        assert (out / name).is_file()
    drafts = [json.loads(line) for line in (out / "drafts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert drafts and all(validate_draft(d) == [] for d in drafts)
    assert all(d["drafted_by"] == "offline" and d["model"] == "" for d in drafts)


def test_offline_run_never_imports_the_openai_client(tmp_path):
    code = (
        "import sys; from brasswork.__main__ import main; "
        f"main(['--input', {str(DATA_DIR)!r}, '--output', {str(tmp_path)!r}, '--offline']); "
        "print('OPENAI_LOADED' if 'openai' in sys.modules else 'OPENAI_NOT_LOADED')"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, check=True)
    assert "OPENAI_NOT_LOADED" in result.stdout


def test_one_failing_application_does_not_stop_drafting(tmp_path, monkeypatch):
    real_draft_text = cli.draft_text
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("boom")
        return real_draft_text(*args, **kwargs)

    monkeypatch.setattr(cli, "draft_text", flaky)
    out = run_cli(tmp_path, monkeypatch)
    drafts = [json.loads(line) for line in (out / "drafts.jsonl").read_text(encoding="utf-8").splitlines()]
    failed = [d for d in drafts if d["review_reasons"] == ["Drafting failed: RuntimeError"]]
    assert len(failed) == 1 and failed[0]["needs_review"] is True
    assert all(validate_draft(d) == [] for d in drafts)


def test_drafts_follow_file_order_and_cover_every_current_application(tmp_path, monkeypatch):
    out = run_cli(tmp_path, monkeypatch)
    draft_ids = [json.loads(l)["application_id"] for l in (out / "drafts.jsonl").read_text(encoding="utf-8").splitlines()]
    superseded = {l.split(",")[0] for l in (out / "superseded.csv").read_text().splitlines()[1:]}
    rejected_lines = {int(l.split(",")[0]) for l in (out / "rejected.csv").read_text().splitlines()[1:]}
    expected = []
    for number, line in enumerate((DATA_DIR / "applications.jsonl").read_text(encoding="utf-8").splitlines(), start=1):
        if number not in rejected_lines:
            app_id = json.loads(line)["application_id"]
            if app_id not in superseded:
                expected.append(app_id)
    assert draft_ids == expected
