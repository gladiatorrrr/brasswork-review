"""Tests for brasswork.rules. The rules are given here directly so the tests don't
depend on the real areas.json (the examiners use other data)."""

from datetime import date

from brasswork.rules import (
    age_on,
    check_age,
    check_application,
    check_area_open,
    check_availability,
    check_induction,
    induction_expiry,
)

AS_OF = date(2026, 12, 1)  # a Tuesday
SLOT_TZ = "Asia/Kolkata"

WOOD = {
    "area_id": "WOOD", "min_age": 16, "guardian_below": 18, "induction": "IND-WOOD",
    "open_slots": [["Tue", "18:00", "21:00"], ["Sat", "10:00", "16:00"]], "status": "open",
}
ELEC = {
    "area_id": "ELEC", "min_age": 12, "guardian_below": 16, "induction": "IND-ELEC",
    "open_slots": [["Mon", "17:00", "20:00"], ["Sun", "11:00", "15:00"]], "status": "open",
}
LASER = {
    "area_id": "LASER", "min_age": 16, "guardian_below": 18, "induction": "IND-LASER",
    "open_slots": [["Fri", "17:00", "20:00"]], "status": "closed",
    "closed_until": "2027-02-15", "note": "Closed for renovation.",
}
RULES = {"as_of": AS_OF, "slot_timezone": SLOT_TZ, "areas": {"WOOD": WOOD, "ELEC": ELEC, "LASER": LASER}}


def make_app(dob="1990-01-01", stated_age=None, guardian=None, inductions=None,
             timezone="Asia/Kolkata", windows=None, areas=("WOOD",)):
    applicant = {"name": "Test Person", "email": "t@example.com", "date_of_birth": dob}
    if stated_age is not None:
        applicant["stated_age"] = stated_age
    return {
        "application_id": "APP-1",
        "applicant": applicant,
        "guardian": guardian,
        "requested_areas": list(areas),
        "availability": {"timezone": timezone, "windows": windows if windows is not None else [], "notes": ""},
        "inductions": inductions or [],
    }


def window(day, start, end):
    return {"day": day, "from": start, "to": end}


# --- area_open --------------------------------------------------------------

def test_open_area_passes():
    assert check_area_open("WOOD", WOOD) == ("pass", "open")


def test_closed_area_fails_with_date_and_note():
    result, detail = check_area_open("LASER", LASER)
    assert result == "fail"
    assert detail == "closed until 2027-02-15: Closed for renovation."


def test_unknown_area_fails():
    result, detail = check_area_open("ROBOTICS", None)
    assert result == "fail" and "unknown area" in detail


def test_closed_and_unknown_areas_get_only_the_area_open_row():
    rows = check_application(make_app(areas=["LASER", "ROBOTICS", "WOOD"]), RULES)
    checks = [(r["area_id"], r["check"]) for r in rows]
    assert checks == [
        ("LASER", "area_open"),
        ("ROBOTICS", "area_open"),
        ("WOOD", "area_open"), ("WOOD", "age"), ("WOOD", "induction"), ("WOOD", "availability"),
    ]


def test_an_area_requested_twice_is_checked_once():
    rows = check_application(make_app(areas=["WOOD", "WOOD"]), RULES)
    assert len(rows) == 4


# --- age --------------------------------------------------------------------

def test_birthday_today_counts():
    assert age_on(date(2010, 12, 1), AS_OF) == 16


def test_birthday_tomorrow_does_not_count_yet():
    assert age_on(date(2010, 12, 2), AS_OF) == 15


def test_leap_day_birthday():
    assert age_on(date(2008, 2, 29), date(2026, 2, 28)) == 17
    assert age_on(date(2008, 2, 29), date(2026, 3, 1)) == 18


def test_adult_passes_and_detail_states_age():
    result, detail = check_age(make_app(dob="1990-01-01"), WOOD, AS_OF)
    assert result == "pass" and "age 36" in detail


def test_under_minimum_age_fails():
    result, detail = check_age(make_app(dob="2012-06-01"), WOOD, AS_OF)  # 14 < 16
    assert result == "fail" and "age 14" in detail and "minimum age 16" in detail


def test_minor_without_guardian_fails():
    result, detail = check_age(make_app(dob="2009-06-01"), WOOD, AS_OF)  # 17 < 18
    assert result == "fail" and "needs a named guardian" in detail


def test_guardian_with_empty_name_does_not_count():
    app = make_app(dob="2009-06-01", guardian={"name": "  ", "phone": "123"})
    assert check_age(app, WOOD, AS_OF)[0] == "fail"


def test_minor_with_named_guardian_passes():
    app = make_app(dob="2009-06-01", guardian={"name": "Parent Person", "relationship": "parent"})
    result, detail = check_age(app, WOOD, AS_OF)
    assert result == "pass" and "guardian" in detail and "age 17" in detail


def test_stated_age_that_disagrees_is_unclear_and_shows_both():
    result, detail = check_age(make_app(dob="2011-04-07", stated_age=19), ELEC, AS_OF)
    assert result == "unclear"
    assert "19" in detail and "gives 15" in detail


def test_stated_age_that_agrees_is_fine():
    assert check_age(make_app(dob="1990-01-01", stated_age=36), WOOD, AS_OF)[0] == "pass"


def test_missing_or_invalid_dob_is_unclear():
    assert check_age(make_app(dob=""), WOOD, AS_OF)[0] == "unclear"
    assert check_age(make_app(dob="2026-02-30"), WOOD, AS_OF)[0] == "unclear"
    assert check_age(make_app(dob="01/02/1990"), WOOD, AS_OF)[0] == "unclear"


def test_dob_in_the_future_is_unclear():
    result, detail = check_age(make_app(dob="2027-01-01"), WOOD, AS_OF)
    assert result == "unclear" and "future" in detail


# --- induction --------------------------------------------------------------

def ind(completed_on, name="IND-WOOD"):
    return [{"induction": name, "completed_on": completed_on}]


def test_valid_induction_passes():
    result, detail = check_induction(make_app(inductions=ind("2026-03-17")), WOOD, AS_OF)
    assert result == "pass" and "valid until 2027-03-16" in detail


def test_induction_expired_yesterday_fails():
    # Completed 2025-11-30 -> expires 2026-11-30, which is the day before as_of.
    result, detail = check_induction(make_app(inductions=ind("2025-11-30")), WOOD, AS_OF)
    assert result == "fail" and detail == "IND-WOOD expired on 2026-11-30"


def test_expiry_day_itself_is_not_valid():
    # Completed exactly one year before as_of: as_of IS the expiry day.
    result, detail = check_induction(make_app(inductions=ind("2025-12-01")), WOOD, AS_OF)
    assert result == "fail" and "expired on 2026-12-01" in detail


def test_day_before_expiry_is_still_valid():
    assert check_induction(make_app(inductions=ind("2025-12-02")), WOOD, AS_OF)[0] == "pass"


def test_induction_in_the_future_is_unclear():
    result, detail = check_induction(make_app(inductions=ind("2027-01-05")), WOOD, AS_OF)
    assert result == "unclear" and "future" in detail


def test_unparseable_completed_on_is_unclear():
    assert check_induction(make_app(inductions=ind("last spring")), WOOD, AS_OF)[0] == "unclear"


def test_no_induction_on_record_fails():
    result, detail = check_induction(make_app(inductions=[]), WOOD, AS_OF)
    assert result == "fail" and "none on record" in detail


def test_induction_for_another_area_does_not_count():
    result, detail = check_induction(make_app(inductions=ind("2026-06-01", name="IND-ELEC")), WOOD, AS_OF)
    assert result == "fail" and "none on record" in detail


def test_newest_of_several_records_is_used():
    records = ind("2024-01-01") + ind("2026-06-01")
    assert check_induction(make_app(inductions=records), WOOD, AS_OF)[0] == "pass"


def test_leap_day_induction_expires_on_28_february():
    assert induction_expiry(date(2024, 2, 29)) == date(2025, 2, 28)
    assert induction_expiry(date(2025, 6, 10)) == date(2026, 6, 10)


# --- availability -----------------------------------------------------------

def avail(windows, timezone="Asia/Kolkata", area=WOOD):
    return check_availability(make_app(windows=windows, timezone=timezone), area, AS_OF, SLOT_TZ)


def test_same_timezone_overlap_passes():
    result, detail = avail([window("Sat", "10:00", "13:00")])
    assert result == "pass" and "by 180 min" in detail


def test_london_window_is_converted_to_ist():
    # December: London is UTC+0, India UTC+5:30. Sat 05:00-07:00 London = Sat 10:30-12:30 IST.
    result, detail = avail([window("Sat", "05:00", "07:00")], timezone="Europe/London")
    assert result == "pass"
    assert "Sat 10:30-12:30 Asia/Kolkata" in detail and "by 120 min" in detail


def test_london_summer_time_is_respected():
    # Same window with as_of in July: London is UTC+1, so it becomes 09:30-11:30 IST.
    july = date(2026, 7, 1)
    result, detail = check_availability(make_app(windows=[window("Sat", "05:00", "07:00")], timezone="Europe/London"),
                                        WOOD, july, SLOT_TZ)
    assert result == "pass" and "Sat 09:30-11:30" in detail and "by 90 min" in detail


def test_singapore_window_moves_to_the_previous_day_in_ist():
    # Mon 01:00-04:00 Singapore (UTC+8) = Sun 22:30-Mon 01:30 IST. ELEC has no slot then.
    # Mon 13:30-15:30 Singapore = Mon 11:00-13:00 IST. Also no slot.
    result, _ = avail([window("Mon", "01:00", "04:00")], timezone="Asia/Singapore", area=ELEC)
    assert result == "fail"
    # Sun slot 11:00-15:00 IST = Sun 13:30-17:30 Singapore.
    result, detail = avail([window("Sun", "14:00", "16:00")], timezone="Asia/Singapore", area=ELEC)
    assert result == "pass" and "Sun 11:30-13:30 Asia/Kolkata" in detail


def test_singapore_monday_morning_matches_a_sunday_ist_slot():
    # A Sunday-night slot only reachable from a Monday window shifted back a day.
    late_sunday = dict(ELEC, open_slots=[["Sun", "21:00", "23:59"]])
    result, detail = avail([window("Mon", "00:00", "02:00")], timezone="Asia/Singapore", area=late_sunday)
    # Mon 00:00-02:00 SGT = Sun 21:30-23:30 IST
    assert result == "pass" and "Sun 21:30-23:30 Asia/Kolkata" in detail


def test_week_boundary_sunday_night_to_monday_morning():
    # Sun 23:00-Mon 02:00 window against a Monday 00:00-03:00 slot: 120 min overlap.
    early_monday = dict(ELEC, open_slots=[["Mon", "00:00", "03:00"]])
    result, detail = avail([window("Sun", "23:00", "02:00")], area=early_monday)
    assert result == "pass" and "by 120 min" in detail


def test_window_ending_at_midnight():
    late = dict(ELEC, open_slots=[["Wed", "21:00", "23:30"]])
    result, detail = avail([window("Wed", "21:00", "00:00")], area=late)
    assert result == "pass" and "Wed 21:00-Thu 00:00" in detail and "by 150 min" in detail


def test_exactly_60_minutes_passes():
    assert avail([window("Sat", "15:00", "17:00")])[0] == "pass"  # slot ends 16:00 -> 60 min


def test_59_minutes_fails():
    result, detail = avail([window("Sat", "15:01", "17:00")])  # 59 min
    assert result == "fail" and "by 59 min" in detail


def test_no_overlap_fails():
    result, detail = avail([window("Mon", "09:00", "10:00")])
    assert result == "fail" and "no window overlaps" in detail


def test_missing_timezone_is_unclear():
    result, detail = avail([window("Sat", "10:00", "13:00")], timezone=None)
    assert result == "unclear" and "time zone missing" in detail


def test_invalid_timezone_is_unclear():
    assert avail([window("Sat", "10:00", "13:00")], timezone="Mars/Olympus")[0] == "unclear"


def test_no_windows_is_unclear_and_shows_notes():
    app = make_app(windows=[])
    app["availability"]["notes"] = "weekday evenings"
    result, detail = check_availability(app, WOOD, AS_OF, SLOT_TZ)
    assert result == "unclear" and "weekday evenings" in detail


def test_malformed_window_is_unclear():
    assert avail([window("Caturday", "10:00", "13:00")])[0] == "unclear"
    assert avail([window("Sat", "10am", "1pm")])[0] == "unclear"


def test_a_good_window_still_passes_next_to_a_malformed_one():
    assert avail([window("Caturday", "10:00", "13:00"), window("Sat", "10:00", "13:00")])[0] == "pass"


def test_full_day_names_are_accepted():
    assert avail([window("saturday", "10:00", "13:00")])[0] == "pass"
