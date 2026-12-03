"""Find people who applied more than once. Their latest submission is the current one.

Identity rule: two applications belong to the SAME person if they have the same
normalised name AND at least one of these also matches:
  (a) normalised email
  (b) date of birth
  (c) normalised phone (last 10 digits)

A shared email or phone with a DIFFERENT name (for example one family email used
by two children) is NOT the same person. When unsure we do not merge: wrongly
hiding an application is worse than staff seeing two.

Matches are grouped transitively: if A matches B and B matches C, then A, B and C
are one person, even if A and C share nothing directly.
"""

import re
from datetime import datetime

from brasswork.text import clean_text


# ---------------------------------------------------------------------------
# Normalising the fields we compare
# ---------------------------------------------------------------------------

def normalise_email(value):
    """Trim, drop invisible characters and any spaces, lowercase. "" if missing."""
    text = clean_text(value)
    return "".join(text.split()).lower()


def normalise_name(value):
    """Trim, drop invisible characters, lowercase, collapse runs of spaces to one."""
    text = clean_text(value)
    return " ".join(text.split()).lower()


def normalise_phone(value):
    """Keep digits only and return the last 10.

    "+91 70000 59432", "070000-59432" and "7000059432" all become "7000059432",
    so a country code or a leading 0 doesn't matter. A number with fewer than
    10 digits returns "" and is never used to match: too short to be sure.
    """
    digits = re.sub(r"\D", "", clean_text(value))
    if len(digits) < 10:
        return ""
    return digits[-10:]


def normalise_dob(value):
    """Date of birth as trimmed text. "" if missing."""
    return clean_text(value)


# ---------------------------------------------------------------------------
# Grouping
# ---------------------------------------------------------------------------

def find_superseded(applications):
    """Split applications into current ones and superseded (earlier) ones.

    `applications` is the list of usable records from the loader, in file order.

    Returns (current, superseded):
      current:    list of current application dicts, in file order
      superseded: list of {"application_id", "replaced_by"} dicts, in file order.
                  replaced_by is the id of the person's LATEST submission,
                  not the next one in a chain.
    """
    groups = _group_same_person(applications)

    replaced_by = {}  # index of an earlier application -> index of the latest one
    for members in groups:
        latest = _pick_latest(applications, members)
        for index in members:
            if index != latest:
                replaced_by[index] = latest

    current = []
    superseded = []
    for index, app in enumerate(applications):
        if index in replaced_by:
            superseded.append({
                "application_id": app["application_id"],
                "replaced_by": applications[replaced_by[index]]["application_id"],
            })
        else:
            current.append(app)
    return current, superseded


def _identity_keys(app):
    """The keys that link this application to others. Each key includes the name,
    so a shared email or phone with a different name never links two people."""
    applicant = app.get("applicant") if isinstance(app.get("applicant"), dict) else {}
    name = normalise_name(applicant.get("name"))
    if not name:
        return []  # can't happen for loader output (name is required), but be safe

    keys = []
    email = normalise_email(applicant.get("email"))
    if email:
        keys.append(("name+email", name, email))
    dob = normalise_dob(applicant.get("date_of_birth"))
    if dob:
        keys.append(("name+dob", name, dob))
    phone = normalise_phone(applicant.get("phone"))
    if phone:
        keys.append(("name+phone", name, phone))
    return keys


def _group_same_person(applications):
    """Return a list of groups; each group is a list of indexes into `applications`.

    Uses "union-find": every application starts as its own group. Whenever two
    applications share a key we join their groups. Joining is transitive by
    construction, so chains A-B-C end up in one group.
    """
    parent = list(range(len(applications)))  # parent[i] == i means i leads its group

    def find(i):
        # Follow parent links up to the group's leader.
        while parent[i] != i:
            i = parent[i]
        return i

    def join(i, j):
        parent[find(j)] = find(i)

    first_index_for_key = {}
    for index, app in enumerate(applications):
        for key in _identity_keys(app):
            if key in first_index_for_key:
                join(first_index_for_key[key], index)
            else:
                first_index_for_key[key] = index

    groups = {}
    for index in range(len(applications)):
        groups.setdefault(find(index), []).append(index)
    return list(groups.values())


def parse_submitted_at(value):
    """Parse an ISO 8601 timestamp WITH a UTC offset into a datetime.

    Returns None if it is missing, can't be parsed, or has no offset. A time
    without an offset can't be safely compared with one that has an offset.
    """
    text = clean_text(value)
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return moment


def _pick_latest(applications, members):
    """Return the index of the latest submission in a group.

    We compare submitted_at as real moments in time, so "10:00+05:30" is earlier
    than "05:00+00:00" even though the text sorts the other way.

    Fallback: if ANY member's submitted_at is missing or unusable, we can't
    compare them fairly, so file order decides for the whole group (the later
    line wins). On an exact tie in time, file order also decides.
    """
    moments = [parse_submitted_at(applications[i].get("submitted_at")) for i in members]
    if any(moment is None for moment in moments):
        return max(members)  # later line in the file wins

    # Sort key (moment, index): the latest moment wins; on a tie the later line wins.
    _latest_moment, latest_index = max(zip(moments, members))
    return latest_index
