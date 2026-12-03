"""Build the full drafts.jsonl line for one application.

The draft has two layers, kept apart on purpose:

  1. TEXT layer (from a text drafter: offline keywords now, a model in phase 6).
     Looks only at the applicant's own words. Gives tags, evidence, and
     text-based review reasons. This is what the evaluation script measures.

  2. APPLICATION layer (this file, plain code). Adds what depends on the rest
     of the application and the rule checks: suggested_areas,
     questions_for_staff, and rule-based review reasons.

Nothing here decides anything. Suggested areas and questions are hints for the
staff member, who makes every decision in the review app.
"""

from brasswork.offline_drafter import make_summary, tag_label
from brasswork.schema import EVIDENCE_FIELDS
from brasswork.text import clean_text

# Which area each tag points to. Tags with no area (software) suggest nothing.
TAG_TO_AREA = {
    "woodworking": "WOOD",
    "electronics": "ELEC",
    "3d_printing": "PRINT3D",
    "laser_cutting": "LASER",
    "textiles": "TEXT",
    "metalwork": "METAL",
    "repair": "ELEC",
}

RULE_PREFIX = "Rule check: "


def text_inputs(app):
    """The parts of an application a text drafter is allowed to see.

    No name, email, phone, date of birth, guardian or emergency contact.
    """
    availability = app.get("availability") if isinstance(app.get("availability"), dict) else {}
    return {
        "experience": app.get("experience"),
        "project_idea": app.get("project_idea"),
        "notes": availability.get("notes") or "",
        "requested_areas": [clean_text(a) for a in app.get("requested_areas") or []],
    }


def evidence_fields(app):
    """Field name -> original text, used to check evidence quotes are exact copies."""
    return {name: app.get(name) if isinstance(app.get(name), str) else "" for name in EVIDENCE_FIELDS}


def build_draft(app, rule_rows, rules, text_draft, drafted_by, model):
    """Combine a text draft with the application-level parts into one drafts.jsonl line."""
    rule_reasons = rule_review_reasons(rule_rows)
    review_reasons = text_draft["review_reasons"] + rule_reasons
    tags = text_draft["tags"]

    # A model draft may bring its own checked summary, area suggestions and questions.
    # Offline drafts (and model drafts missing these parts) use the code versions.
    if text_draft.get("summary_is_final"):
        summary = text_draft["summary"]
    else:
        summary = make_summary(tags, len(review_reasons))
    suggestions = text_draft.get("suggested_areas") or suggested_areas(tags, app, rules)
    questions = questions_for_staff(rule_rows, text_draft["review_reasons"], rules)
    for question in text_draft.get("model_questions", []):
        if question not in questions:
            questions.append(question)

    return {
        "application_id": app["application_id"],
        "tags": tags,
        "summary": summary,
        "suggested_areas": suggestions,
        "evidence": text_draft["evidence"],
        "questions_for_staff": questions,
        "needs_review": bool(review_reasons),
        "review_reasons": review_reasons,
        "drafted_by": drafted_by,
        "model": model,
    }


def error_draft(application_id, problem, drafted_by="offline", model=""):
    """A safe placeholder draft when drafting one application fails, so the run can go on."""
    return {
        "application_id": application_id,
        "tags": [],
        "summary": "No draft could be produced for this application. A person should read it.",
        "suggested_areas": [],
        "evidence": [],
        "questions_for_staff": [],
        "needs_review": True,
        "review_reasons": [f"Drafting failed: {problem}"],
        "drafted_by": drafted_by,
        "model": model,
    }


# ---------------------------------------------------------------------------
# suggested_areas
# ---------------------------------------------------------------------------

def suggested_areas(tags, app, rules):
    """One suggestion per area the tags point to, if that area exists in areas.json.

    The reason says which tags led to it, whether the applicant asked for it,
    and whether it is closed.
    """
    requested = {clean_text(a) for a in app.get("requested_areas") or []}

    tags_for_area = {}  # area_id -> tags pointing to it, in tag order
    for tag in tags:
        area_id = TAG_TO_AREA.get(tag)
        if area_id and area_id in rules["areas"]:
            tags_for_area.setdefault(area_id, []).append(tag)

    suggestions = []
    for area_id, area_tags in tags_for_area.items():
        area = rules["areas"][area_id]
        reason = f"Text mentions {' and '.join(tag_label(t) for t in area_tags)}"
        reason += "; requested by the applicant" if area_id in requested else "; not requested by the applicant"
        if area.get("status") != "open":
            reason += f"; this area is closed until {area.get('closed_until', 'further notice')}"
        suggestions.append({"area_id": area_id, "reason": reason})
    return suggestions


# ---------------------------------------------------------------------------
# Rule-based review reasons and questions
# ---------------------------------------------------------------------------

def rule_review_reasons(rule_rows):
    """Review reasons from the rule checks: any unclear check, an age fail, a closed/unknown area.

    A missing induction is NOT a reason: it just means an induction needs booking.
    """
    reasons = []
    for row in rule_rows:
        needs_person = (
            row["result"] == "unclear"
            or (row["check"] == "age" and row["result"] == "fail")
            or (row["check"] == "area_open" and row["result"] == "fail")
        )
        if needs_person:
            reason = f"{RULE_PREFIX}{row['area_id']} {row['check']} is {row['result']}: {row['detail']}"
            if reason not in reasons:
                reasons.append(reason)
    return reasons


def questions_for_staff(rule_rows, text_review_reasons, rules):
    """Questions for the reviewer, built from rule results that need a person.

    Rows with the same check, result and detail for several areas become one
    question naming all those areas (for example a missing time zone).
    """
    grouped = {}  # (check, result, detail) -> [area_id, ...]
    for row in rule_rows:
        if row["result"] == "pass":
            continue
        if row["check"] == "induction" and row["result"] == "fail":
            continue  # normal: an induction gets booked
        grouped.setdefault((row["check"], row["result"], row["detail"]), []).append(row["area_id"])

    questions = []
    for (check, result, detail), area_ids in grouped.items():
        areas = ", ".join(area_ids)
        questions.append(_question(check, result, detail, areas, area_ids, rules))

    if any(reason.startswith("Text asks staff a question") for reason in text_review_reasons):
        questions.append("The applicant asks a question in their text. Who should reply?")
    return questions


def _question(check, result, detail, areas, area_ids, rules):
    if check == "area_open":
        if area_ids[0] not in rules["areas"]:
            return f"Requested area {areas} is not a known area. Which area did the applicant mean?"
        return f"Requested {areas} is {detail}. How should this request be handled?"
    if check == "age":
        if result == "unclear":
            return f"{areas}: {detail}. Which is correct?"
        if "guardian" in detail:
            return f"{areas}: {detail}. Ask for a guardian's name and contact details?"
        return f"{areas}: {detail}. How should this request be handled?"
    if check == "availability":
        if result == "unclear":
            return f"{areas}: {detail}. Confirm the applicant's availability?"
        return f"{areas}: {detail}. Does the applicant have other times?"
    return f"{areas}: {check} is {result} ({detail}). Please check."
