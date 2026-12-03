"""The shape of one drafts.jsonl line, and checks that a draft has exactly that shape.

Both drafters (offline now, the language model in phase 6) must produce drafts
that pass `validate_draft`. Drafts from the model are untrusted, so these
checks matter most there.
"""

ALLOWED_TAGS = [
    "woodworking", "electronics", "3d_printing", "laser_cutting",
    "textiles", "metalwork", "software", "repair",
]

# Field name -> the Python type its value must have, in the order of the brief.
DRAFT_FIELDS = {
    "application_id": str,
    "tags": list,
    "summary": str,
    "suggested_areas": list,
    "evidence": list,
    "questions_for_staff": list,
    "needs_review": bool,
    "review_reasons": list,
    "drafted_by": str,
    "model": str,
}

# The free-text fields evidence may quote from.
EVIDENCE_FIELDS = ["experience", "project_idea"]


def validate_draft(draft):
    """Return a list of problems with the draft's shape. An empty list means it is valid."""
    if not isinstance(draft, dict):
        return ["draft is not an object"]

    problems = []
    missing = [name for name in DRAFT_FIELDS if name not in draft]
    extra = [name for name in draft if name not in DRAFT_FIELDS]
    if missing:
        problems.append(f"missing fields: {', '.join(missing)}")
    if extra:
        problems.append(f"unexpected fields: {', '.join(extra)}")

    for name, expected_type in DRAFT_FIELDS.items():
        if name in draft and not isinstance(draft[name], expected_type):
            problems.append(f"{name} must be {expected_type.__name__}")
    if problems:
        return problems  # the checks below assume the basic types are right

    for tag in draft["tags"]:
        if tag not in ALLOWED_TAGS:
            problems.append(f"tag {tag!r} is not in the allowed list")
    if len(set(map(str, draft["tags"]))) != len(draft["tags"]):
        problems.append("tags contain duplicates")

    if not draft["summary"].strip():
        problems.append("summary is empty")

    problems += _check_list_of_objects(draft["suggested_areas"], "suggested_areas", ["area_id", "reason"])
    problems += _check_list_of_objects(draft["evidence"], "evidence", ["field", "quote"])
    problems += _check_list_of_strings(draft["questions_for_staff"], "questions_for_staff")
    problems += _check_list_of_strings(draft["review_reasons"], "review_reasons")

    if draft["review_reasons"] and not draft["needs_review"]:
        problems.append("review_reasons given but needs_review is false")
    if draft["needs_review"] and not draft["review_reasons"]:
        problems.append("needs_review is true but no review_reasons are given")
    return problems


def evidence_problems(evidence, fields):
    """Check every evidence quote is copied exactly from the field it names.

    `fields` maps field name -> that field's original text, e.g.
    {"experience": "...", "project_idea": "..."}.
    Returns a list of problems (empty = all quotes are exact).
    """
    problems = []
    for item in evidence:
        field = item.get("field")
        quote = item.get("quote")
        if field not in fields:
            problems.append(f"evidence names unknown field {field!r}")
        elif not isinstance(quote, str) or not quote.strip():
            problems.append(f"evidence quote for {field} is empty")
        elif quote not in fields[field]:
            problems.append(f"evidence quote is not an exact copy from {field}: {quote[:60]!r}")
    return problems


def _check_list_of_objects(items, name, keys):
    problems = []
    for item in items:
        if not isinstance(item, dict) or sorted(item) != sorted(keys):
            problems.append(f"each {name} item must have exactly the keys {keys}")
        elif not all(isinstance(item[key], str) for key in keys):
            problems.append(f"{name} values must be text")
    return problems


def _check_list_of_strings(items, name):
    if all(isinstance(item, str) for item in items):
        return []
    return [f"{name} must be a list of text"]
