"""Tests for the review web app, using FastAPI's TestClient (no real server, no network)."""

import csv
import io
import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from brasswork import __main__ as pipeline
from brasswork.app.server import create_app
from brasswork.app.store import DecisionStore

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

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


def decide(client, app_id, decision, reason="", staff="Asha"):
    return client.post(f"/applications/{app_id}/decision", data={"decision": decision, "reason": reason, "staff_name": staff},
                       follow_redirects=False)


# --- list -----------------------------------------------------------------------

def test_list_loads_with_counts(client, outputs):
    page = client.get("/")
    assert page.status_code == 200
    assert "Current applications" in page.text
    drafts = (outputs[1] / "drafts.jsonl").read_text(encoding="utf-8").splitlines()
    assert f"Showing {len(drafts)} of {len(drafts)}" in page.text


def test_filters_narrow_the_list(client):
    everything = client.get("/").text
    flagged = client.get("/?needs_review=yes").text
    assert "Showing" in flagged and flagged.count("<tr>") < everything.count("<tr>")
    assert "APP-XSS1" in client.get("/?q=xss1").text
    assert "APP-XSS1" not in client.get("/?q=xss1&area=ELEC").text


def test_decision_status_filter(client):
    decide(client, "APP-XSS1", "more_info")
    page = client.get("/?status=more_info").text
    assert "APP-XSS1" in page and "Showing 1 of" in page


def test_superseded_and_rejected_pages(client, outputs):
    superseded = list(csv.DictReader(open(outputs[1] / "superseded.csv", encoding="utf-8")))
    page = client.get("/superseded").text
    for row in superseded:
        assert row["application_id"] in page and row["replaced_by"] in page
    assert "Why it couldn" in client.get("/rejected").text


# --- detail ----------------------------------------------------------------------

def test_detail_shows_all_sections_and_the_draft_banner(client, outputs):
    page = client.get(f"/applications/{first_current_id(outputs)}").text
    assert "1. The application" in page and "2. Rule checks" in page and "4. Your decision" in page
    assert "DRAFT — written by offline (keyword rules). Not a decision." in page


def test_rule_results_use_icon_and_word_not_only_colour(client):
    page = client.get("/applications/APP-XSS1").text
    assert "✓ pass" in page and "✗ fail" in page  # WOOD passes age; no induction on record fails


def test_unknown_application_is_404(client):
    assert client.get("/applications/APP-NOPE").status_code == 404


def test_all_applicant_and_draft_text_is_escaped(client):
    for url in ["/applications/APP-XSS1", "/?q=xss1"]:
        page = client.get(url).text
        assert "<script>alert" not in page
        assert "<img src=x" not in page
        assert "<b onmouseover" not in page
    detail = client.get("/applications/APP-XSS1").text
    assert "&lt;script&gt;alert(&#x27;experience&#x27;)&lt;/script&gt;" in detail
    assert "&lt;img src=x onerror=alert(&#x27;project&#x27;)&gt;" in detail


# --- decisions -------------------------------------------------------------------------

def test_decline_without_reason_is_refused_by_the_server(client):
    response = decide(client, "APP-XSS1", "decline", reason="   ")
    assert response.status_code == 400
    assert "A reason is required to decline." in response.text
    assert "Undecided" in client.get("/applications/APP-XSS1").text


def test_unknown_decision_value_is_refused(client):
    assert decide(client, "APP-XSS1", "approve_everything").status_code == 400


def test_missing_staff_name_is_refused(client):
    assert decide(client, "APP-XSS1", "book_induction", staff="").status_code == 400


def test_changing_a_decision_adds_history(client, tmp_path):
    assert decide(client, "APP-XSS1", "more_info", reason="Which shelf size?").status_code == 303
    assert decide(client, "APP-XSS1", "decline", reason="Under-age for the woodshop", staff="Ravi").status_code == 303
    store = DecisionStore(tmp_path / "decisions.db")
    history = store.history("APP-XSS1")
    assert [(h["previous_decision"], h["decision"]) for h in history] == [(None, "more_info"), ("more_info", "decline")]
    assert store.current("APP-XSS1")["staff_name"] == "Ravi"
    page = client.get("/applications/APP-XSS1").text
    assert "Ask for more information → Decline" in page and "Under-age for the woodshop" in page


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


# --- export ------------------------------------------------------------------------------

def test_export_decisions_csv(client):
    decide(client, "APP-XSS1", "more_info")
    decide(client, "APP-XSS1", "decline", reason="Duplicate of a paper form")
    response = client.get("/export/decisions.csv")
    assert response.headers["content-type"].startswith("text/csv")
    assert "decisions.csv" in response.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert list(rows[0]) == ["application_id", "decision", "reason", "staff_name", "decided_at"]
    assert rows == [{"application_id": "APP-XSS1", "decision": "decline", "reason": "Duplicate of a paper form",
                     "staff_name": "Asha", "decided_at": rows[0]["decided_at"]}]  # latest only


def test_export_history_csv(client):
    decide(client, "APP-XSS1", "more_info")
    decide(client, "APP-XSS1", "book_induction")
    rows = list(csv.DictReader(io.StringIO(client.get("/export/decision_history.csv").text)))
    assert [r["decision"] for r in rows] == ["more_info", "book_induction"]


# --- missing outputs ------------------------------------------------------------------------

def test_missing_output_folder_shows_a_clear_message(tmp_path):
    client = TestClient(create_app(DATA_DIR, tmp_path / "no-output-here", tmp_path / "decisions.db"))
    page = client.get("/")
    assert page.status_code == 503
    assert "Pipeline outputs not found" in page.text and "drafts.jsonl" in page.text
    assert "python -m brasswork --input" in page.text
