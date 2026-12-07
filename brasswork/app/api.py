"""Build the JSON the review app's frontend shows. Plain functions, no web code.

Every value sent to the browser is plain data (strings, numbers, lists). The
frontend shows it as text through React, which escapes it, so an application
that contains "<script>" is shown as those characters, never run.

Nothing here decides anything about an applicant. The draft is passed through
exactly as the pipeline wrote it, and kept apart from staff decisions.
"""

import json

from brasswork.app.store import DECISIONS

RULE_RESULTS = ("pass", "fail", "unclear")
CHECK_ORDER = ["area_open", "age", "induction", "availability"]

# Labels for the application fields shown in the detail page.
TEXT_FIELDS = [("experience", "Experience"), ("project_idea", "Project idea")]


# ---------------------------------------------------------------------------
# List rows and filters
# ---------------------------------------------------------------------------

def rule_summary(rule_rows):
    """Count pass / fail / unclear and pick one overall result for the list.

    Two kinds of "fail" are not held against the whole application:

    - An area that can't be booked (unknown, or closed: its area_open check failed)
      is listed in unavailable_areas and left out, so the application is judged on
      the areas it can get. If NONE of its areas can be booked, that is a fail.
    - An induction "fail" only means no valid induction is on record yet, which is
      normal for a new person (booking one is the point). Those areas are listed in
      needs_induction and the overall result says so, instead of "pass".

    counts are for the checks other than the induction, in the areas that are judged.

    Overall, first match wins: "fail" (a check failed), "unclear" (a check is unclear),
    "needs_induction" (all else passes, an induction is missing), "pass" (everything
    passes, inductions included), "none" (no checks at all).
    """
    by_area = {}
    for row in rule_rows:
        by_area.setdefault(row["area_id"], []).append(row)

    unavailable = [area_id for area_id, rows in by_area.items()
                   if any(r["check"] == "area_open" and r["result"] == "fail" for r in rows)]
    nothing_bookable = bool(by_area) and len(unavailable) == len(by_area)

    counts = {result: 0 for result in RULE_RESULTS}
    needs_induction = []
    for area_id, rows in by_area.items():
        # Skip unavailable areas, unless no area is available: then their fails count.
        if area_id in unavailable and not nothing_bookable:
            continue
        for row in rows:
            if row["check"] == "induction":
                # Not in the counts (they show the other checks), except a record we can't read.
                if row["result"] == "fail":
                    needs_induction.append(area_id)
                elif row["result"] == "unclear":
                    counts["unclear"] += 1
            elif row["result"] in counts:
                counts[row["result"]] += 1

    if counts["fail"]:
        overall = "fail"
    elif counts["unclear"]:
        overall = "unclear"
    elif needs_induction:
        overall = "needs_induction"
    elif counts["pass"]:
        overall = "pass"
    else:
        overall = "none"
    return {"overall": overall, "counts": counts,
            "needs_induction": needs_induction, "unavailable_areas": unavailable}


def list_rows(data, decisions):
    """One small summary per current application, in the pipeline's order."""
    rows = []
    for app_id in data.current_ids:
        draft = data.drafts.get(app_id, {})
        application = data.applications.get(app_id, {})
        decision = decisions.get(app_id)
        rows.append({
            "id": app_id,
            "name": data.applicant_name(app_id),
            "channel": _text(application.get("channel")),
            "areas": [_text(area) for area in _as_list(application.get("requested_areas"))],
            "tags": [_text(tag) for tag in _as_list(draft.get("tags"))],
            "needs_review": bool(draft.get("needs_review")),
            "rules": rule_summary(data.rule_rows.get(app_id, [])),
            "decision": decision["decision"] if decision else "undecided",
        })
    return rows


def matches(row, filters):
    """True if a list row passes every filter that is set. Empty filter = no limit."""
    q = filters.get("q", "").lower()
    if q and q not in row["id"].lower() and q not in row["name"].lower():
        return False

    area = filters.get("area", "")
    if area and area not in row["areas"]:
        return False

    rules = filters.get("rules", "")
    counts = row["rules"]["counts"]
    if rules == "pass" and row["rules"]["overall"] != "pass":
        return False
    if rules == "induction" and row["rules"]["overall"] != "needs_induction":
        return False
    if rules == "fail" and counts["fail"] == 0:
        return False
    if rules == "unclear" and counts["unclear"] == 0:
        return False
    if rules == "issues" and counts["fail"] + counts["unclear"] == 0:
        return False

    review = filters.get("review", "")
    if review == "yes" and not row["needs_review"]:
        return False
    if review == "no" and row["needs_review"]:
        return False

    decision = filters.get("decision", "")
    if decision == "decided" and row["decision"] == "undecided":
        return False
    if decision and decision != "decided" and row["decision"] != decision:
        return False

    channel = filters.get("channel", "")
    if channel and row["channel"] != channel:
        return False
    return True


def overview(rows):
    """The numbers on the four overview cards (always over ALL current applications)."""
    undecided = sum(1 for row in rows if row["decision"] == "undecided")
    return {
        "current": len(rows),
        "undecided": undecided,
        "needs_review": sum(1 for row in rows if row["needs_review"]),
        "decided": len(rows) - undecided,
    }


def meta(data, rows, allowed_tags):
    """Everything the top bar and the filter menus need."""
    drafted_by = {}
    models = []
    for draft in data.drafts.values():
        source = _text(draft.get("drafted_by")) or "unknown"
        drafted_by[source] = drafted_by.get(source, 0) + 1
        model = _text(draft.get("model"))
        if model and model not in models:
            models.append(model)
    return {
        "overview": overview(rows),
        "areas": [{"id": area_id, "name": name} for area_id, name in data.area_names.items()],
        "tags": list(allowed_tags),
        "channels": sorted({row["channel"] for row in rows if row["channel"]}),
        "decisions": [{"id": key, "label": label} for key, label in DECISIONS.items()],
        "drafted_by": drafted_by,
        "models": models,
        "rejected_count": len(data.rejected),
        "superseded_count": len(data.superseded),
    }


# ---------------------------------------------------------------------------
# Detail page
# ---------------------------------------------------------------------------

def detail(data, app_id, current, history):
    """Everything about one current application, for the detail page."""
    application = data.applications.get(app_id, {})
    return {
        "id": app_id,
        "name": data.applicant_name(app_id),
        "channel": _text(application.get("channel")),
        "submitted_at": _text(application.get("submitted_at")),
        "replaces": data.replaces.get(app_id, []),
        "application": application_fields(application, data.area_names),
        "rules": rules_by_area(data.rule_rows.get(app_id, []), data.area_names),
        "draft": data.drafts.get(app_id, {}),
        "decision": current,
        "history": history,
    }


def application_fields(application, area_names):
    """The application as two lists of {label, value} with every value turned into text.

    text_blocks: the applicant's long free-text answers, shown as paragraphs.
    fields:      everything else, shown as a key/value grid.
    Turning values into text here means the frontend never has to guess what
    shape a field has (applicants and staff typists make mistakes).
    """
    applicant = application.get("applicant") if isinstance(application.get("applicant"), dict) else {}
    availability = application.get("availability") if isinstance(application.get("availability"), dict) else {}

    text_blocks = [{"label": label, "value": _text(application.get(key))} for key, label in TEXT_FIELDS]
    text_blocks.append({"label": "Availability notes", "value": _text(availability.get("notes"))})

    areas = [_text(a) for a in _as_list(application.get("requested_areas"))]
    fields = [
        ("Email", applicant.get("email")),
        ("Phone", applicant.get("phone")),
        ("Date of birth", applicant.get("date_of_birth")),
        ("Stated age", applicant.get("stated_age")),
        ("Guardian", application.get("guardian")),
        ("Requested areas", ", ".join(f"{a} ({area_names[a]})" if a in area_names else a for a in areas)),
        ("Time zone", availability.get("timezone")),
        ("Availability", _windows_text(availability.get("windows"))),
        ("Inductions on record", _inductions_text(application.get("inductions"))),
        ("Emergency contact", application.get("emergency_contact")),
        ("Submitted", application.get("submitted_at")),
        ("Channel", application.get("channel")),
    ]
    return {"text_blocks": text_blocks,
            "fields": [{"label": label, "value": _text(value)} for label, value in fields]}


def rules_by_area(rule_rows, area_names):
    """Rule rows grouped per requested area, checks in the usual order."""
    groups = {}
    for row in rule_rows:
        groups.setdefault(row["area_id"], []).append(row)
    result = []
    for area_id, rows in groups.items():
        rows.sort(key=lambda r: CHECK_ORDER.index(r["check"]) if r["check"] in CHECK_ORDER else len(CHECK_ORDER))
        result.append({
            "area_id": area_id,
            "area_name": area_names.get(area_id, ""),
            "checks": [{"check": r["check"], "result": r["result"], "detail": r["detail"]} for r in rows],
        })
    return result


def excluded(data):
    """The rejected lines and the superseded applications, with names for the links."""
    superseded = [{
        "application_id": row["application_id"],
        "name": data.applicant_name(row["application_id"]),
        "replaced_by": row["replaced_by"],
        "replaced_by_name": data.applicant_name(row["replaced_by"]),
    } for row in data.superseded]
    return {"rejected": data.rejected, "superseded": superseded}


# ---------------------------------------------------------------------------
# Small helpers: turn any value into display text
# ---------------------------------------------------------------------------

def _text(value):
    """Any value as text: "" for missing, strings as they are, anything else as compact JSON."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        # e.g. a guardian or emergency contact: "Pooja Fernandes, +91..., parent"
        return ", ".join(_text(v) for v in value.values() if v not in (None, ""))
    return json.dumps(value, ensure_ascii=False)


def _as_list(value):
    return value if isinstance(value, list) else []


def _windows_text(windows):
    if not isinstance(windows, list):
        return _text(windows)
    parts = []
    for window in windows:
        if isinstance(window, dict):
            parts.append(f"{_text(window.get('day'))} {_text(window.get('from'))}–{_text(window.get('to'))}")
        else:
            parts.append(_text(window))
    return "; ".join(parts)


def _inductions_text(inductions):
    if not isinstance(inductions, list):
        return _text(inductions)
    parts = []
    for item in inductions:
        if isinstance(item, dict):
            parts.append(f"{_text(item.get('induction'))} on {_text(item.get('completed_on'))}")
        else:
            parts.append(_text(item))
    return "; ".join(parts) if parts else "none"
