"""Read applications.jsonl line by line and decide which lines are usable.

A line is usable when it is a JSON object with the fields the data dictionary
calls required:
  - an application_id
  - an applicant name
  - at least one way to contact them (email or phone)
  - at least one requested area

Every other line goes to the rejected list with a reason. The loader never
raises because of one bad line.

Other fields (date of birth, availability, inductions, ...) are NOT checked
here. A bad value there does not make the whole application useless: the rule
checks report it as "unclear" so a person can look at it.
"""

import json
import re

from brasswork.text import clean_text


def load_applications(path):
    """Read the JSONL file at `path`.

    Returns (applications, rejected):
      applications: list of the usable application dicts, in file order
      rejected:     list of dicts with keys line_number, application_id, reason
    """
    applications = []
    rejected = []
    first_line_for_id = {}    # application_id -> line number where we accepted it
    first_line_for_text = {}  # exact line text -> line number where we first saw it

    # Open in binary and decode each line ourselves, so one line with broken
    # encoding is rejected on its own instead of crashing the whole read.
    with open(path, "rb") as f:
        for line_number, raw_bytes in enumerate(f, start=1):  # line_number counts from 1
            record, reason = _parse_line(raw_bytes)

            if record is None:
                rejected.append(_rejection(line_number, _guess_application_id(raw_bytes), reason))
                continue

            app_id = clean_text(record.get("application_id"))
            problems = _find_problems(record)
            if problems:
                rejected.append(_rejection(line_number, app_id, "; ".join(problems)))
                continue

            line_text = raw_bytes.strip()
            if line_text in first_line_for_text:
                earlier = first_line_for_text[line_text]
                rejected.append(_rejection(line_number, app_id, f"exact duplicate of line {earlier}"))
                continue
            first_line_for_text[line_text] = line_number

            if app_id in first_line_for_id:
                # application_id is meant to be unique per submission. We keep the
                # first line we accepted and reject the later one.
                earlier = first_line_for_id[app_id]
                rejected.append(
                    _rejection(line_number, app_id, f"duplicate application_id, already used on line {earlier}")
                )
                continue
            first_line_for_id[app_id] = line_number

            applications.append(record)

    return applications, rejected


def _parse_line(raw_bytes):
    """Turn one raw line into a dict.

    Returns (record, None) on success, or (None, reason) if the line can't be used.
    """
    try:
        # "utf-8-sig" also removes a byte order mark if the file starts with one.
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, "line is not valid UTF-8 text"

    if not text.strip():
        return None, "blank line"

    text = text.strip()  # remove the newline so error positions are counted on this line
    try:
        record = json.loads(text)
    except json.JSONDecodeError as error:
        reason = f"invalid JSON: {error.msg} at character {error.colno} of {len(text)}"
        if error.pos >= len(text):
            reason += " (the line ends early: it looks cut off)"
        return None, reason

    if not isinstance(record, dict):
        return None, "line is valid JSON but not a JSON object"

    return record, None


def _guess_application_id(raw_bytes):
    """Best effort: find "application_id": "..." in a line that is not valid JSON.

    This only fills in the application_id column of rejected.csv so staff can
    find the application. It is "" if nothing that looks like an id is there.
    """
    text = raw_bytes.decode("utf-8", errors="replace")
    match = re.search(r'"application_id"\s*:\s*"([^"]*)"', text)
    return clean_text(match.group(1)) if match else ""


def _find_problems(record):
    """List every reason the record fails the required-field rules (empty list = fine)."""
    problems = []

    if not isinstance(record.get("application_id"), str) or not clean_text(record.get("application_id")):
        problems.append("missing application_id")

    applicant = record.get("applicant")
    if not isinstance(applicant, dict):
        problems.append("missing applicant details")
        applicant = {}  # so the checks below report the specific missing fields too

    if not isinstance(applicant.get("name"), str) or not clean_text(applicant.get("name")):
        problems.append("missing applicant name")

    email = clean_text(applicant.get("email"))
    phone = clean_text(applicant.get("phone"))
    if not email and not phone:
        problems.append("no way to contact the applicant (no email and no phone)")

    areas = record.get("requested_areas")
    if not isinstance(areas, list) or len(areas) == 0:
        problems.append("no requested areas")
    elif not all(isinstance(area, str) and clean_text(area) for area in areas):
        problems.append("requested_areas must be a list of area ids (text)")

    return problems


def _rejection(line_number, application_id, reason):
    return {"line_number": line_number, "application_id": application_id, "reason": reason}
