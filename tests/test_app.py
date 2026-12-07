"""Tests for the review web app's JSON API and exports, using FastAPI's TestClient (no real server, no network)."""

import csv
import io
import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from brasswork import __main__ as pipeline
from brasswork.app import api
from brasswork.app.server import DIST_DIR, create_app
from brasswork.app.store import DecisionStore

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
FRONTEND_SRC = ROOT / "frontend" / "src"

XSS_APP = {
    "application_id": "APP-XSS1",
    "submitted_at": "2026-11-20T10:00:00+05:30",
    "channel": "web",
    "applicant": {"name": "<script>alert('name')</script>", "email": "x@example.com", "phone": "",
                  "date_of_birth": "1990-01-01"},
    "guardian": None,
    "requested_areas": ["WOOD"],
    "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "10:00", "to": "13:00"}],
                     "notes": "<b onmouseover=alert(1)>hover</b>"},
    "experience": "I build shelves. <script>alert('experience')</script>",
    "project_idea": "A shelf <img src=x onerror=alert('project')> for my books.",
    "inductions": [],
    "emergency_contact": None,
}


@pytest.fixture(scope="module")
def outputs(tmp_path_factory):
    """Run the offline pipeline once on the provided data plus one script-injection application."""
    root = tmp_path_factory.mktemp("app")
    input_dir = root / "input"
    input_dir.mkdir()
    shutil.copy(DATA_DIR / "areas.json", input_dir / "areas.json")
    original = (DATA_DIR / "applications.jsonl").read_text(encoding="utf-8")
    (input_dir / "applications.jsonl").write_text(original + json.dumps(XSS_APP) + "\n", encoding="utf-8")
    output_dir = root / "output"
    pipeline.main(["--input", str(input_dir), "--output", str(output_dir), "--offline"])
    return input_dir, output_dir


@pytest.fixture
def client(outputs, tmp_path):
    input_dir, output_dir = outputs
    return TestClient(create_app(input_dir, output_dir, tmp_path / "decisions.db"))


def first_current_id(outputs):
    first_line = (outputs[1] / "drafts.jsonl").read_text(encoding="utf-8").splitlines()[0]
    return json.loads(first_line)["application_id"]


def decide(client, app_id, decision, reason="", staff="Asha", note=""):
    return client.post(f"/api/applications/{app_id}/decision",
                       json={"decision": decision, "reason": reason, "staff_name": staff, "note": note})


def list_ids(client, query=""):
    return [row["id"] for row in client.get(f"/api/applications{query}").json()["rows"]]


# --- list -----------------------------------------------------------------------

def test_list_returns_every_current_application(client, outputs):
    data = client.get("/api/applications").json()
    drafts = (outputs[1] / "drafts.jsonl").read_text(encoding="utf-8").splitlines()
    assert data["total"] == len(drafts) == len(data["rows"])
    row = data["rows"][0]
    assert set(row) == {"id", "name", "channel", "areas", "tags", "needs_review", "rules", "decision"}
    assert row["decision"] == "undecided"


def test_meta_has_overview_counts_and_filter_options(client):
    meta = client.get("/api/meta").json()
    assert meta["overview"]["current"] == meta["overview"]["undecided"]
    assert meta["overview"]["decided"] == 0
    assert {"web", "paper"} <= set(meta["channels"])
    assert "WOOD" in [area["id"] for area in meta["areas"]]
    assert meta["drafted_by"] == {"offline": meta["overview"]["current"]} and meta["models"] == []


def test_filters_narrow_the_list(client):
    everything = list_ids(client)
    flagged = list_ids(client, "?review=yes")
    assert 0 < len(flagged) < len(everything)
    assert list_ids(client, "?q=xss1") == ["APP-XSS1"]
    assert list_ids(client, "?q=xss1&area=ELEC") == []
    assert set(list_ids(client, "?channel=paper")).isdisjoint(list_ids(client, "?channel=web"))
    issues = set(list_ids(client, "?rules=issues"))
    assert set(list_ids(client, "?rules=pass")).isdisjoint(issues)


def test_decision_filters(client):
    decide(client, "APP-XSS1", "more_info")
    assert list_ids(client, "?decision=more_info") == ["APP-XSS1"]
    assert list_ids(client, "?decision=decided") == ["APP-XSS1"]
    assert "APP-XSS1" not in list_ids(client, "?decision=undecided")
    assert client.get("/api/meta").json()["overview"]["decided"] == 1


def test_missing_induction_is_its_own_result_not_pass(client):
    row = next(r for r in client.get("/api/applications?q=xss1").json()["rows"])
    # WOOD: area open, age and availability pass, but no induction on record.
    assert row["rules"] == {"overall": "needs_induction", "counts": {"pass": 3, "fail": 0, "unclear": 0},
                            "needs_induction": ["WOOD"], "unavailable_areas": []}
    assert "APP-XSS1" in list_ids(client, "?rules=induction")
    assert "APP-XSS1" not in list_ids(client, "?rules=pass")
    assert "APP-XSS1" not in list_ids(client, "?rules=issues")


def _check(area, check, result):
    return {"area_id": area, "check": check, "result": result, "detail": ""}


def _passing_area(area, induction="pass"):
    return [_check(area, "area_open", "pass"), _check(area, "age", "pass"),
            _check(area, "induction", induction), _check(area, "availability", "pass")]


def test_rule_summary_all_pass_needs_the_induction_too():
    assert api.rule_summary(_passing_area("WOOD"))["overall"] == "pass"
    # The counts are for the other checks only, whether or not the induction is on record.
    assert api.rule_summary(_passing_area("WOOD"))["counts"] == {"pass": 3, "fail": 0, "unclear": 0}
    assert api.rule_summary(_passing_area("WOOD", induction="fail"))["overall"] == "needs_induction"
    # An induction record that can't be read is unclear, not a missing induction.
    assert api.rule_summary(_passing_area("WOOD", induction="unclear"))["overall"] == "unclear"


def test_rule_summary_ignores_an_unknown_area_when_another_can_be_booked():
    # Like APP-33641: ELEC passes (no induction yet), ROBOTICS is not a real area.
    rows = _passing_area("ELEC", induction="fail") + [_check("ROBOTICS", "area_open", "fail")]
    summary = api.rule_summary(rows)
    assert summary["overall"] == "needs_induction"
    assert summary["unavailable_areas"] == ["ROBOTICS"]
    assert summary["counts"] == {"pass": 3, "fail": 0, "unclear": 0}


def test_rule_summary_fails_when_no_requested_area_can_be_booked():
    # Like APP-89616: the only area asked for is closed.
    summary = api.rule_summary([_check("LASER", "area_open", "fail")])
    assert summary["overall"] == "fail"
    assert summary["counts"]["fail"] == 1


def test_rule_summary_still_fails_on_a_real_problem_in_a_bookable_area():
    rows = _passing_area("ELEC") + [_check("ROBOTICS", "area_open", "fail")]
    rows[1] = _check("ELEC", "age", "fail")
    assert api.rule_summary(rows)["overall"] == "fail"


def test_excluded_lists(client, outputs):
    superseded = list(csv.DictReader(open(outputs[1] / "superseded.csv", encoding="utf-8")))
    rejected = list(csv.DictReader(open(outputs[1] / "rejected.csv", encoding="utf-8")))
    data = client.get("/api/excluded").json()
    assert [r["application_id"] for r in data["superseded"]] == [r["application_id"] for r in superseded]
    assert data["superseded"][0]["replaced_by"] == superseded[0]["replaced_by"]
    assert data["rejected"] == rejected


# --- detail ----------------------------------------------------------------------

def test_detail_has_application_rules_draft_and_no_decision(client, outputs):
    app_id = first_current_id(outputs)
    data = client.get(f"/api/applications/{app_id}").json()
    assert data["id"] == app_id
    assert [b["label"] for b in data["application"]["text_blocks"]] == ["Experience", "Project idea", "Availability notes"]
    assert data["rules"] and {c["check"] for c in data["rules"][0]["checks"]} <= {"area_open", "age", "induction", "availability"}
    assert data["draft"]["application_id"] == app_id and data["draft"]["drafted_by"] == "offline"
    assert data["decision"] is None and data["history"] == []


def test_unknown_application_is_404_with_a_message(client):
    response = client.get("/api/applications/APP-NOPE")
    assert response.status_code == 404
    assert response.json()["detail"] == "No current application APP-NOPE."


def test_applicant_text_is_sent_as_plain_json_data(client):
    """The API returns the text unchanged, as JSON (never as HTML). React shows it as text."""
    response = client.get("/api/applications/APP-XSS1")
    assert response.headers["content-type"].startswith("application/json")
    data = response.json()
    assert data["name"] == "<script>alert('name')</script>"
    assert data["application"]["text_blocks"][0]["value"] == "I build shelves. <script>alert('experience')</script>"


def test_frontend_never_inserts_html():
    """React escapes text unless dangerouslySetInnerHTML (or innerHTML) is used. Our code uses neither."""
    sources = list(FRONTEND_SRC.glob("*.js*"))
    assert sources
    for path in sources:
        code = path.read_text(encoding="utf-8")
        assert "dangerouslySetInnerHTML" not in code, path.name
        assert "innerHTML" not in code, path.name


def test_frontend_is_served_at_the_root(client):
    if not (DIST_DIR / "index.html").is_file():
        pytest.skip("frontend not built")
    page = client.get("/")
    assert page.status_code == 200 and '<div id="root">' in page.text


# --- decisions -------------------------------------------------------------------------

def test_decline_without_reason_is_refused_by_the_server(client):
    response = decide(client, "APP-XSS1", "decline", reason="   ")
    assert response.status_code == 400
    assert response.json()["detail"] == "A reason is required to decline."
    assert client.get("/api/applications/APP-XSS1").json()["decision"] is None


def test_unknown_decision_value_is_refused(client):
    assert decide(client, "APP-XSS1", "approve_everything").status_code == 400


def test_missing_staff_name_is_refused(client):
    assert decide(client, "APP-XSS1", "book_induction", staff="").status_code == 400


def test_body_that_is_not_a_json_object_is_refused(client):
    assert client.post("/api/applications/APP-XSS1/decision", content="decision=decline").status_code == 400
    assert client.post("/api/applications/APP-XSS1/decision", json=["decline"]).status_code == 400


def test_changing_a_decision_adds_history(client, tmp_path):
    assert decide(client, "APP-XSS1", "more_info", reason="Which shelf size?").status_code == 200
    response = decide(client, "APP-XSS1", "decline", reason="Under-age for the woodshop", staff="Ravi", note="Called mum")
    assert response.status_code == 200
    history = response.json()["history"]
    assert [(h["previous_decision"], h["decision"]) for h in history] == [(None, "more_info"), ("more_info", "decline")]
    assert response.json()["decision"]["staff_name"] == "Ravi"
    assert history[1]["note"] == "Called mum"
    store = DecisionStore(tmp_path / "decisions.db")
    assert len(store.history("APP-XSS1")) == 2


def test_history_rows_cannot_be_changed_or_deleted(client, tmp_path):
    decide(client, "APP-XSS1", "book_induction")
    conn = sqlite3.connect(tmp_path / "decisions.db")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("UPDATE decision_history SET decision = 'decline'")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("DELETE FROM decision_history")
    conn.close()


def test_drafts_are_never_stored_in_the_database(client, tmp_path):
    decide(client, "APP-XSS1", "book_induction")
    conn = sqlite3.connect(tmp_path / "decisions.db")
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    conn.close()
    assert tables <= {"decisions", "decision_history", "sqlite_sequence"}


def test_old_database_without_note_column_is_upgraded(tmp_path):
    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE decisions (application_id TEXT PRIMARY KEY, decision TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '',
                                staff_name TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE decision_history (id INTEGER PRIMARY KEY AUTOINCREMENT, application_id TEXT NOT NULL,
                                       decision TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', staff_name TEXT NOT NULL,
                                       created_at TEXT NOT NULL, previous_decision TEXT);
        INSERT INTO decision_history (application_id, decision, staff_name, created_at) VALUES ('APP-1', 'more_info', 'Asha', 'then');
    """)
    conn.close()
    store = DecisionStore(db)
    store.record("APP-1", "book_induction", "", "Asha", note="ok")
    assert [(h["decision"], h["note"]) for h in store.history("APP-1")] == [("more_info", ""), ("book_induction", "ok")]


# --- export ------------------------------------------------------------------------------

def test_export_decisions_csv(client):
    decide(client, "APP-XSS1", "more_info")
    decide(client, "APP-XSS1", "decline", reason="Duplicate of a paper form", note="see APP-1")
    response = client.get("/export/decisions.csv")
    assert response.headers["content-type"].startswith("text/csv")
    assert "decisions.csv" in response.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert list(rows[0]) == ["application_id", "decision", "reason", "note", "staff_name", "decided_at"]
    assert rows == [{"application_id": "APP-XSS1", "decision": "decline", "reason": "Duplicate of a paper form",
                     "note": "see APP-1", "staff_name": "Asha", "decided_at": rows[0]["decided_at"]}]  # latest only


def test_export_history_csv(client):
    decide(client, "APP-XSS1", "more_info")
    decide(client, "APP-XSS1", "book_induction")
    rows = list(csv.DictReader(io.StringIO(client.get("/export/decision_history.csv").text)))
    assert [r["decision"] for r in rows] == ["more_info", "book_induction"]


# --- missing outputs ------------------------------------------------------------------------

def test_missing_output_folder_gives_a_clear_message(tmp_path):
    client = TestClient(create_app(DATA_DIR, tmp_path / "no-output-here", tmp_path / "decisions.db"))
    response = client.get("/api/meta")
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "Pipeline outputs not found" in detail and "drafts.jsonl" in detail
    assert "python -m brasswork --input" in detail
