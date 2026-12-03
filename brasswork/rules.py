"""Check each current application against the rules in areas.json.

This is plain code: no language model is involved. For every requested area we
run four checks, in this order:

  area_open     is the area known and open to new people?
  age           old enough, and a named guardian if young enough to need one?
  induction     is a valid safety induction for this area already on record?
  availability  does an applicant window overlap an open slot by 60+ minutes?

A closed or unknown area gets ONLY its area_open row.

Each check returns (result, detail). result is "pass", "fail" or "unclear".
"unclear" means the data is missing or contradictory and a person must look.

Everything is judged on the "as_of" date and in the "slot_timezone" given in
areas.json. Neither is hardcoded here.
"""

import json
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from brasswork.text import clean_text

CHECK_ORDER = ["area_open", "age", "induction", "availability"]

MIN_OVERLAP_MINUTES = 60

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]  # index = Python's weekday()
FULL_DAY_NAMES = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


# ---------------------------------------------------------------------------
# Loading areas.json
# ---------------------------------------------------------------------------

def load_rules(path):
    """Read areas.json.

    Returns a dict:
      as_of:          datetime.date to judge everything on
      slot_timezone:  IANA name the open slots are written in
      areas:          {area_id: area dict}
    """
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {
        "as_of": date.fromisoformat(data["as_of"]),
        "slot_timezone": data["slot_timezone"],
        "areas": {area["area_id"]: area for area in data["areas"]},
    }


# ---------------------------------------------------------------------------
# Running all checks
# ---------------------------------------------------------------------------

def check_all(applications, rules):
    """Run the checks for every application. Returns rows for rule_checks.csv."""
    rows = []
    for app in applications:
        rows.extend(check_application(app, rules))
    return rows


def check_application(app, rules):
    """Rows for one application: for each requested area, the checks in CHECK_ORDER."""
    rows = []
    app_id = app["application_id"]

    for area_id in _requested_area_ids(app):
        area = rules["areas"].get(area_id)

        result, detail = check_area_open(area_id, area)
        rows.append(_row(app_id, area_id, "area_open", result, detail))
        if result != "pass":
            continue  # closed or unknown area: only the area_open row

        result, detail = check_age(app, area, rules["as_of"])
        rows.append(_row(app_id, area_id, "age", result, detail))

        result, detail = check_induction(app, area, rules["as_of"])
        rows.append(_row(app_id, area_id, "induction", result, detail))

        result, detail = check_availability(app, area, rules["as_of"], rules["slot_timezone"])
        rows.append(_row(app_id, area_id, "availability", result, detail))

    return rows


def _requested_area_ids(app):
    """The requested area ids, trimmed, each listed once, in the order given."""
    area_ids = []
    for value in app.get("requested_areas") or []:
        area_id = clean_text(value)
        if area_id and area_id not in area_ids:
            area_ids.append(area_id)
    return area_ids


def _row(app_id, area_id, check, result, detail):
    return {"application_id": app_id, "area_id": area_id, "check": check, "result": result, "detail": detail}


# ---------------------------------------------------------------------------
# Check 1: area_open
# ---------------------------------------------------------------------------

def check_area_open(area_id, area):
    """pass if the area exists in areas.json and its status is "open"."""
    if area is None:
        return "fail", f"unknown area: {area_id} is not in areas.json"

    status = area.get("status")
    if status == "open":
        return "pass", "open"

    note = area.get("note", "")
    if area.get("closed_until"):
        detail = f"closed until {area['closed_until']}"
    else:
        detail = f"not open (status: {status})"
    if note:
        detail += f": {note}"
    return "fail", detail


# ---------------------------------------------------------------------------
# Check 2: age
# ---------------------------------------------------------------------------

def check_age(app, area, as_of):
    """Age from date_of_birth on as_of, compared with min_age and guardian_below."""
    applicant = app.get("applicant") if isinstance(app.get("applicant"), dict) else {}

    dob = parse_date(applicant.get("date_of_birth"))
    if dob is None:
        return "unclear", f"date of birth missing or not a valid date: {applicant.get('date_of_birth')!r}"
    if dob > as_of:
        return "unclear", f"date of birth {dob} is in the future"

    age = age_on(dob, as_of)

    # If the applicant also wrote their age and it disagrees, we don't guess which is right.
    stated = applicant.get("stated_age")
    if stated is not None and stated != "":
        stated_age = _to_int(stated)
        if stated_age is None:
            return "unclear", f"stated age {stated!r} is not a number; date of birth gives {age}"
        if stated_age != age:
            return "unclear", f"stated age {stated_age} but date of birth {dob} gives {age} on {as_of}"

    min_age = area["min_age"]
    guardian_below = area["guardian_below"]

    if age < min_age:
        return "fail", f"age {age} is under the minimum age {min_age}"

    if age < guardian_below:
        if _has_named_guardian(app):
            return "pass", f"age {age}; under {guardian_below}, and a named guardian is on record"
        return "fail", f"age {age}; under {guardian_below}, so needs a named guardian, but none is given"

    return "pass", f"age {age} (minimum {min_age})"


def age_on(dob, on_date):
    """Whole years between dob and on_date: subtract one if the birthday hasn't come yet.

    Someone born on 29 February turns a year older on 1 March in non-leap years,
    because (2, 28) < (2, 29).
    """
    birthday_not_reached = (on_date.month, on_date.day) < (dob.month, dob.day)
    return on_date.year - dob.year - (1 if birthday_not_reached else 0)


def _has_named_guardian(app):
    guardian = app.get("guardian")
    return isinstance(guardian, dict) and bool(clean_text(guardian.get("name")))


def _to_int(value):
    """An int from an int or a string of digits, else None. True/False are not ages."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = clean_text(value)
    return int(text) if text.isdigit() else None


# ---------------------------------------------------------------------------
# Check 3: induction
# ---------------------------------------------------------------------------

def induction_expiry(completed_on):
    """The date an induction stops being valid: the same calendar day one year later.

    "Valid for 12 months" is read as: valid on every day BEFORE this date, and
    NOT valid on the expiry day itself. Example: completed 2025-12-01 -> valid up
    to and including 2026-11-30, expired on 2026-12-01.

    29 February has no same day next year, so it expires on 28 February (the
    last day of February). That keeps the induction inside 12 months.
    """
    try:
        return completed_on.replace(year=completed_on.year + 1)
    except ValueError:  # only 29 February gets here
        return date(completed_on.year + 1, 2, 28)


def check_induction(app, area, as_of):
    """pass if an induction for this area was completed and has not expired by as_of."""
    needed = area["induction"]
    inductions = app.get("inductions")
    if inductions is None:
        inductions = []
    if not isinstance(inductions, list):
        return "unclear", f"inductions field can't be read: {inductions!r}"

    # All records of the induction this area needs (someone may have done it twice).
    matching = [x for x in inductions if isinstance(x, dict) and clean_text(x.get("induction")) == needed]
    if not matching:
        return "fail", f"{needed}: none on record"

    expired = []   # expiry dates of records that have run out
    problems = []  # records we can't judge
    for record in matching:
        completed = parse_date(record.get("completed_on"))
        if completed is None:
            problems.append(f"completed_on {record.get('completed_on')!r} is not a valid date")
        elif completed > as_of:
            problems.append(f"completed_on {completed} is in the future")
        else:
            expires = induction_expiry(completed)
            if as_of < expires:
                return "pass", f"{needed} completed {completed}, valid until {expires - timedelta(days=1)}"
            expired.append(expires)

    # No valid record. If one record can't be judged it might be the valid one, so ask a person.
    if problems:
        return "unclear", f"{needed}: " + "; ".join(problems)
    return "fail", f"{needed} expired on {max(expired)}"


# ---------------------------------------------------------------------------
# Check 4: availability
# ---------------------------------------------------------------------------

def check_availability(app, area, as_of, slot_timezone):
    """pass if any applicant window overlaps any open slot by at least 60 minutes.

    How times are compared:
      1. Pick one real reference week: the Monday-to-Sunday week containing as_of.
      2. Turn each applicant window into real start/end datetimes in the
         applicant's own time zone. zoneinfo applies the right UTC offset for
         those dates, so daylight saving time is handled.
      3. Turn each open slot into real datetimes in slot_timezone, same week.
      4. Compare actual moments in time and measure the overlap in minutes.

    Applicant windows are also built for the week before and the week after, so
    a window that a time zone shift pushes past Sunday midnight (or before
    Monday 00:00) is still compared with the right slot.
    """
    availability = app.get("availability")
    if not isinstance(availability, dict):
        return "unclear", "availability is missing"

    notes = clean_text(availability.get("notes"))
    notes_text = f" (notes: {notes!r})" if notes else ""

    tz_name = clean_text(availability.get("timezone"))
    if not tz_name:
        return "unclear", "time zone missing, so windows can't be compared" + notes_text
    applicant_tz = _get_zone(tz_name)
    if applicant_tz is None:
        return "unclear", f"time zone {tz_name!r} is not a valid IANA time zone" + notes_text

    windows = availability.get("windows")
    if not isinstance(windows, list) or not windows:
        return "unclear", "no availability windows given" + notes_text

    slot_tz = ZoneInfo(slot_timezone)
    week_monday = as_of - timedelta(days=as_of.weekday())

    slots = []
    for day, start, end in area.get("open_slots", []):
        span = _make_span(week_monday, day, start, end, slot_tz)
        if span is not None:
            slots.append(span)

    best_minutes = 0
    best_text = ""
    malformed = []
    for window in windows:
        if not isinstance(window, dict):
            malformed.append(repr(window))
            continue
        for week_shift in (-7, 0, 7):
            span = _make_span(week_monday + timedelta(days=week_shift),
                              window.get("day"), window.get("from"), window.get("to"), applicant_tz)
            if span is None:
                malformed.append(f"{window.get('day')} {window.get('from')}-{window.get('to')}")
                break
            local = span  # in the applicant's time zone, for the detail text
            converted = (span[0].astimezone(slot_tz), span[1].astimezone(slot_tz))
            for slot in slots:
                minutes = overlap_minutes(converted, slot)
                if minutes > best_minutes:
                    best_minutes = minutes
                    best_text = (f"applicant {_describe(local)} {tz_name} = {_describe(converted)} "
                                 f"{slot_timezone} overlaps open slot {_describe(slot)} by {minutes} min")

    if best_minutes >= MIN_OVERLAP_MINUTES:
        return "pass", best_text
    if malformed:
        return "unclear", "can't read window(s): " + ", ".join(malformed) + notes_text
    if best_minutes > 0:
        return "fail", f"best overlap is under {MIN_OVERLAP_MINUTES} min: {best_text}"
    return "fail", f"no window overlaps an open slot (times compared in {slot_timezone})"


def overlap_minutes(span_a, span_b):
    """Minutes two (start, end) datetime spans share. 0 if they don't touch."""
    start = max(span_a[0], span_b[0])
    end = min(span_a[1], span_b[1])
    if end <= start:
        return 0
    return int((end - start).total_seconds() // 60)


def _make_span(week_monday, day, start_text, end_text, zone):
    """Real (start, end) datetimes for a weekly window like ("Sat", "10:00", "14:00").

    Returns None if the day or a time can't be read.

    An end time of 00:00, or any end time earlier than the start, means the
    window runs past midnight and ends on the next day. Start == end is treated
    as unreadable (a zero-length or 24-hour window is not clear).
    """
    day_index = _day_index(day)
    start_minutes = _minutes(start_text)
    end_minutes = _minutes(end_text)
    if day_index is None or start_minutes is None or end_minutes is None:
        return None
    if start_minutes == end_minutes or start_minutes >= 24 * 60:
        return None
    if end_minutes < start_minutes:
        end_minutes += 24 * 60  # crosses midnight

    day_date = week_monday + timedelta(days=day_index)
    midnight = datetime(day_date.year, day_date.month, day_date.day, tzinfo=zone)
    return midnight + timedelta(minutes=start_minutes), midnight + timedelta(minutes=end_minutes)


def _day_index(value):
    """0 for Monday ... 6 for Sunday. Accepts "Sat", "sat", "Saturday". None otherwise."""
    text = clean_text(value).lower()
    for index, full_name in enumerate(FULL_DAY_NAMES):
        if text == full_name or text == full_name[:3]:
            return index
    return None


def _minutes(value):
    """Minutes after midnight for "HH:MM" (00:00 to 24:00). None if unreadable."""
    text = clean_text(value)
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
    if not match:
        return None
    hours, minutes = int(match.group(1)), int(match.group(2))
    if minutes > 59 or hours > 24 or (hours == 24 and minutes != 0):
        return None
    return hours * 60 + minutes


def _describe(span):
    """'Sat 10:30-12:30', or 'Wed 21:00-Thu 00:00' when it ends on another day."""
    start, end = span
    if end.date() == start.date():
        return f"{DAY_NAMES[start.weekday()]} {start:%H:%M}-{end:%H:%M}"
    return f"{DAY_NAMES[start.weekday()]} {start:%H:%M}-{DAY_NAMES[end.weekday()]} {end:%H:%M}"


def _get_zone(name):
    """ZoneInfo for an IANA name, or None if the name isn't a real time zone."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Shared helper
# ---------------------------------------------------------------------------

def parse_date(value):
    """A date from 'YYYY-MM-DD' text, or None if missing or not a real date."""
    text = clean_text(value)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:  # e.g. 2026-02-30
        return None
