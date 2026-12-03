"""Tests for brasswork.repeats: who is the same person, and which submission is current."""

from brasswork.repeats import find_superseded, normalise_email, normalise_name, normalise_phone


def make_app(app_id, name="Asha Rao", email="", phone="", dob="", submitted_at="2026-11-01T10:00:00+05:30"):
    return {
        "application_id": app_id,
        "submitted_at": submitted_at,
        "applicant": {"name": name, "email": email, "phone": phone, "date_of_birth": dob},
        "requested_areas": ["WOOD"],
    }


def current_ids(apps):
    current, _ = find_superseded(apps)
    return [a["application_id"] for a in current]


def superseded_pairs(apps):
    _, superseded = find_superseded(apps)
    return [(row["application_id"], row["replaced_by"]) for row in superseded]


# --- normalising -----------------------------------------------------------

def test_normalise_email():
    assert normalise_email("  ASHA.RAO​@EXAMPLE.COM ") == "asha.rao@example.com"
    assert normalise_email(None) == ""


def test_normalise_name():
    assert normalise_name("  Asha   RAO ") == "asha rao"


def test_normalise_phone():
    assert normalise_phone("+91 70000 59432") == "7000059432"
    assert normalise_phone("070000-59432") == "7000059432"
    assert normalise_phone("12345") == ""  # too short to trust


# --- who is the same person -----------------------------------------------

def test_uppercase_and_zero_width_email_is_the_same_person():
    # Same name, same email once normalised; different phone and no DOB match needed.
    first = make_app("A1", email="asha.rao@example.com", phone="+91 70000 11111", submitted_at="2026-11-01T10:00:00+05:30")
    second = make_app("A2", email="ASHA.RAO​@EXAMPLE.COM", phone="70000-22222", submitted_at="2026-11-20T10:00:00+05:30")
    assert superseded_pairs([first, second]) == [("A1", "A2")]


def test_family_email_with_different_names_is_not_merged():
    child1 = make_app("A1", name="Kid One", email="family@example.net", dob="2011-01-01")
    child2 = make_app("A2", name="Kid Two", email="family@example.net", dob="2013-01-01")
    assert current_ids([child1, child2]) == ["A1", "A2"]
    assert superseded_pairs([child1, child2]) == []


def test_shared_phone_with_different_names_is_not_merged():
    a = make_app("A1", name="Kid One", phone="+91 70000 33333")
    b = make_app("A2", name="Kid Two", phone="7000033333")
    assert superseded_pairs([a, b]) == []


def test_same_name_and_dob_with_different_email_is_merged():
    old = make_app("A1", email="old@example.com", dob="1990-05-05", submitted_at="2026-11-01T10:00:00+05:30")
    new = make_app("A2", email="new@example.com", dob="1990-05-05", submitted_at="2026-11-02T10:00:00+05:30")
    assert superseded_pairs([old, new]) == [("A1", "A2")]


def test_same_name_and_phone_is_merged():
    old = make_app("A1", phone="+91 70000 44444", submitted_at="2026-11-01T10:00:00+05:30")
    new = make_app("A2", phone="07000044444", submitted_at="2026-11-02T10:00:00+05:30")
    assert superseded_pairs([old, new]) == [("A1", "A2")]


def test_same_name_only_is_not_merged():
    # Two different people can share a name; nothing else links them.
    a = make_app("A1", email="one@example.com", dob="1990-01-01")
    b = make_app("A2", email="two@example.com", dob="1985-01-01")
    assert superseded_pairs([a, b]) == []


def test_name_matching_ignores_case_and_extra_spaces():
    a = make_app("A1", name="Asha Rao", dob="1990-01-01", submitted_at="2026-11-01T10:00:00+05:30")
    b = make_app("A2", name="  asha   RAO ", dob="1990-01-01", submitted_at="2026-11-02T10:00:00+05:30")
    assert superseded_pairs([a, b]) == [("A1", "A2")]


def test_grouping_is_transitive():
    # A-B share an email, B-C share a DOB; A and C share nothing directly but are one person.
    a = make_app("A1", email="x@example.com", dob="", submitted_at="2026-11-01T10:00:00+05:30")
    b = make_app("A2", email="x@example.com", dob="1990-01-01", submitted_at="2026-11-02T10:00:00+05:30")
    c = make_app("A3", email="y@example.com", dob="1990-01-01", submitted_at="2026-11-03T10:00:00+05:30")
    assert current_ids([a, b, c]) == ["A3"]


# --- which submission wins ------------------------------------------------

def test_later_instant_wins_even_if_the_text_sorts_earlier():
    # 05:00 in London (UTC+0) is 10:30 IST: later than 10:00 IST, though "05:00" < "10:00" as text.
    ist = make_app("A1", dob="1990-01-01", submitted_at="2026-11-10T10:00:00+05:30")
    london = make_app("A2", dob="1990-01-01", submitted_at="2026-11-10T05:00:00+00:00")
    assert superseded_pairs([london, ist]) == [("A1", "A2")]


def test_three_submission_chain_all_point_to_the_latest():
    first = make_app("A1", dob="1990-01-01", submitted_at="2026-11-01T10:00:00+05:30")
    latest = make_app("A3", dob="1990-01-01", submitted_at="2026-11-03T10:00:00+05:30")
    middle = make_app("A2", dob="1990-01-01", submitted_at="2026-11-02T10:00:00+05:30")
    assert superseded_pairs([first, latest, middle]) == [("A1", "A3"), ("A2", "A3")]
    assert current_ids([first, latest, middle]) == ["A3"]


def test_unparseable_submitted_at_falls_back_to_file_order():
    early_line = make_app("A1", dob="1990-01-01", submitted_at="2026-12-31T10:00:00+05:30")
    later_line = make_app("A2", dob="1990-01-01", submitted_at="last tuesday")
    assert superseded_pairs([early_line, later_line]) == [("A1", "A2")]


def test_timestamp_without_offset_falls_back_to_file_order():
    early_line = make_app("A1", dob="1990-01-01", submitted_at="2026-12-31T10:00:00+05:30")
    later_line = make_app("A2", dob="1990-01-01", submitted_at="2026-11-01T10:00:00")
    assert superseded_pairs([early_line, later_line]) == [("A1", "A2")]


def test_exact_tie_falls_back_to_file_order():
    a = make_app("A1", dob="1990-01-01", submitted_at="2026-11-01T10:00:00+05:30")
    b = make_app("A2", dob="1990-01-01", submitted_at="2026-11-01T04:30:00+00:00")  # same instant
    assert superseded_pairs([a, b]) == [("A1", "A2")]


def test_people_who_applied_once_are_all_current():
    apps = [make_app("A1", name="One", dob="1990-01-01"), make_app("A2", name="Two", dob="1990-01-01")]
    assert current_ids(apps) == ["A1", "A2"]
