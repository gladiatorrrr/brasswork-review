"""Tests for brasswork.loader: every kind of bad line is rejected with a reason, never a crash."""

import json

from brasswork.loader import load_applications


def make_app(**changes):
    """A small valid application. Pass keyword arguments to change fields."""
    app = {
        "application_id": "APP-1",
        "submitted_at": "2026-11-01T10:00:00+05:30",
        "channel": "web",
        "applicant": {"name": "Test Person", "email": "t@example.com", "phone": "", "date_of_birth": "1990-01-01"},
        "guardian": None,
        "requested_areas": ["WOOD"],
        "availability": {"timezone": "Asia/Kolkata", "windows": [], "notes": ""},
        "experience": "",
        "project_idea": "",
        "inductions": [],
        "emergency_contact": None,
    }
    app.update(changes)
    return app


def write_lines(tmp_path, lines):
    """Write lines to a file. Dicts are dumped as JSON, strings are written as they are."""
    path = tmp_path / "applications.jsonl"
    text = "\n".join(json.dumps(line) if isinstance(line, dict) else line for line in lines) + "\n"
    path.write_text(text, encoding="utf-8")
    return path


def load(tmp_path, lines):
    return load_applications(write_lines(tmp_path, lines))


def test_valid_line_is_accepted(tmp_path):
    apps, rejected = load(tmp_path, [make_app()])
    assert [a["application_id"] for a in apps] == ["APP-1"]
    assert rejected == []


def test_trailing_newline_is_not_a_line(tmp_path):
    apps, rejected = load(tmp_path, [make_app()])  # write_lines ends the file with "\n"
    assert len(apps) == 1 and rejected == []


def test_broken_json_is_rejected_and_reading_continues(tmp_path):
    apps, rejected = load(tmp_path, ['{"application_id": "APP-1", "applicant": {"name": ', make_app(application_id="APP-2")])
    assert [a["application_id"] for a in apps] == ["APP-2"]
    assert rejected[0]["line_number"] == 1
    assert rejected[0]["reason"].startswith("invalid JSON")
    assert "cut off" in rejected[0]["reason"]
    # The id is recovered from the broken text so staff can find the application.
    assert rejected[0]["application_id"] == "APP-1"


def test_broken_json_without_a_readable_id(tmp_path):
    _, rejected = load(tmp_path, ["{not json at all"])
    assert rejected[0]["application_id"] == ""
    assert "cut off" not in rejected[0]["reason"]


def test_json_that_is_not_an_object_is_rejected(tmp_path):
    _, rejected = load(tmp_path, ["[1, 2, 3]", '"just a string"'])
    assert [r["line_number"] for r in rejected] == [1, 2]
    assert all("not a JSON object" in r["reason"] for r in rejected)


def test_blank_line_is_rejected_with_its_line_number(tmp_path):
    apps, rejected = load(tmp_path, [make_app(), "   ", make_app(application_id="APP-2")])
    assert len(apps) == 2
    assert rejected == [{"line_number": 2, "application_id": "", "reason": "blank line"}]


def test_invalid_utf8_line_is_rejected(tmp_path):
    path = tmp_path / "applications.jsonl"
    path.write_bytes(b'{"application_id": "\xff\xfe"}\n' + json.dumps(make_app()).encode() + b"\n")
    apps, rejected = load_applications(path)
    assert len(apps) == 1
    assert "UTF-8" in rejected[0]["reason"]


def test_byte_order_mark_at_start_is_ignored(tmp_path):
    path = tmp_path / "applications.jsonl"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps(make_app()).encode() + b"\n")
    apps, rejected = load_applications(path)
    assert len(apps) == 1 and rejected == []


def test_missing_or_empty_application_id(tmp_path):
    no_id = make_app()
    del no_id["application_id"]
    _, rejected = load(tmp_path, [no_id, make_app(application_id="  "), make_app(application_id=123)])
    assert len(rejected) == 3
    assert all("missing application_id" in r["reason"] for r in rejected)


def test_missing_or_blank_name(tmp_path):
    blank = make_app(applicant={"name": "   ", "email": "a@b.com"})
    invisible = make_app(application_id="APP-2", applicant={"name": "​", "email": "a@b.com"})
    _, rejected = load(tmp_path, [blank, invisible])
    assert [r["application_id"] for r in rejected] == ["APP-1", "APP-2"]
    assert all("missing applicant name" in r["reason"] for r in rejected)


def test_applicant_not_an_object(tmp_path):
    _, rejected = load(tmp_path, [make_app(applicant="Test Person")])
    assert "missing applicant details" in rejected[0]["reason"]


def test_no_email_and_no_phone(tmp_path):
    empty = make_app(applicant={"name": "A", "email": "", "phone": ""})
    missing = make_app(application_id="APP-2", applicant={"name": "A"})
    nulls = make_app(application_id="APP-3", applicant={"name": "A", "email": None, "phone": None})
    _, rejected = load(tmp_path, [empty, missing, nulls])
    assert len(rejected) == 3
    assert all("no way to contact" in r["reason"] for r in rejected)


def test_phone_only_or_email_only_is_enough(tmp_path):
    phone_only = make_app(applicant={"name": "A", "email": "", "phone": "+91 70000 00000"})
    email_only = make_app(application_id="APP-2", applicant={"name": "A", "email": "a@b.com"})
    number_phone = make_app(application_id="APP-3", applicant={"name": "A", "phone": 7000000000})
    apps, rejected = load(tmp_path, [phone_only, email_only, number_phone])
    assert len(apps) == 3 and rejected == []


def test_no_requested_areas(tmp_path):
    no_key = make_app()
    del no_key["requested_areas"]
    lines = [
        make_app(requested_areas=[]),
        make_app(application_id="APP-2", requested_areas=None),
        make_app(application_id="APP-3", requested_areas="WOOD"),
    ]
    no_key["application_id"] = "APP-4"
    _, rejected = load(tmp_path, lines + [no_key])
    assert len(rejected) == 4
    assert all("no requested areas" in r["reason"] for r in rejected)


def test_requested_areas_with_non_text_items(tmp_path):
    _, rejected = load(tmp_path, [make_app(requested_areas=["WOOD", 5])])
    assert "list of area ids" in rejected[0]["reason"]


def test_unknown_area_is_not_a_loader_problem(tmp_path):
    # Unknown areas are reported by the rule checks (area_open), not rejected here.
    apps, rejected = load(tmp_path, [make_app(requested_areas=["ROBOTICS"])])
    assert len(apps) == 1 and rejected == []


def test_all_problems_are_listed_together(tmp_path):
    _, rejected = load(tmp_path, [{"applicant": {}, "requested_areas": []}])
    reason = rejected[0]["reason"]
    for part in ["missing application_id", "missing applicant name", "no way to contact", "no requested areas"]:
        assert part in reason


def test_exact_duplicate_line_is_rejected(tmp_path):
    apps, rejected = load(tmp_path, [make_app(), make_app()])
    assert len(apps) == 1
    assert rejected == [{"line_number": 2, "application_id": "APP-1", "reason": "exact duplicate of line 1"}]


def test_same_id_different_content_keeps_the_first(tmp_path):
    second = make_app(experience="different text")
    apps, rejected = load(tmp_path, [make_app(), second])
    assert apps[0]["experience"] == ""
    assert rejected[0]["line_number"] == 2
    assert "duplicate application_id" in rejected[0]["reason"]


def test_id_of_a_rejected_line_can_be_used_later(tmp_path):
    # Line 1 is unusable, so its id was never accepted and line 2 is fine.
    apps, rejected = load(tmp_path, [make_app(requested_areas=[]), make_app()])
    assert len(apps) == 1 and len(rejected) == 1


def test_bad_optional_fields_do_not_reject(tmp_path):
    # Wrong types in non-required fields are for the rule checks to report as "unclear".
    odd = make_app(availability="whenever", inductions="none", applicant={"name": "A", "email": "a@b", "date_of_birth": "soon"})
    apps, rejected = load(tmp_path, [odd])
    assert len(apps) == 1 and rejected == []
