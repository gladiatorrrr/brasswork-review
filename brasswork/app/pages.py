"""HTML for the review app, built on the server.

SAFETY RULE: every value that comes from data (applicant text, drafts, rule
details, staff input) goes through esc() before it is put into the page.
Some applications contain HTML and JavaScript; escaping turns "<img onerror=...>"
into harmless text that is shown, not run. Nothing here builds HTML from data
without esc(), and the page's JavaScript never inserts data as HTML.
"""

import html
from urllib.parse import quote

from brasswork.app.store import DECISIONS

STATUS_LABELS = {"undecided": "Undecided", "book_induction": "Booked", "more_info": "More info", "decline": "Declined"}
RESULT_ICONS = {"pass": "✓", "fail": "✗", "unclear": "?"}
EMPTY = '<span class="muted">-</span>'  # shown for an empty value


def esc(value):
    """Escape any value for safe use in HTML text or a quoted attribute."""
    return html.escape("" if value is None else str(value), quote=True)


def app_link(application_id, text=None):
    return f'<a href="/applications/{esc(quote(application_id, safe=""))}">{esc(text or application_id)}</a>'


def layout(title, body, notice=""):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} · Brasswork review</title>
<link rel="stylesheet" href="/static/style.css">
</head>
<body>
<header class="top">
  <a class="brand" href="/">Brasswork review</a>
  <nav><a href="/">Applications</a> <a href="/superseded">Superseded</a> <a href="/rejected">Rejected</a>
  <a href="/export">Export</a></nav>
</header>
<main>
{notice}
{body}
</main>
<script src="/static/app.js"></script>
</body>
</html>"""


def missing_outputs_page(data):
    items = "".join(f"<li><code>{esc(name)}</code></li>" for name in data.missing)
    body = f"""<h1>Pipeline outputs not found</h1>
<div class="box warn">
<p>The app needs the pipeline's output files in <code>{esc(data.output_dir)}</code> and the applications in
<code>{esc(data.input_dir)}</code>. Missing:</p>
<ul>{items}</ul>
<p>Run the pipeline first, then restart the app:</p>
<pre>python -m brasswork --input {esc(data.input_dir)} --output {esc(data.output_dir)} --offline</pre>
</div>"""
    return layout("Run the pipeline first", body)


def error_page(title, message):
    return layout(title, f'<h1>{esc(title)}</h1><div class="box warn"><p>{esc(message)}</p></div>'
                         '<p><a href="/">Back to the list</a></p>')


# ---------------------------------------------------------------------------
# List page
# ---------------------------------------------------------------------------

def list_page(rows, all_rows, filters, area_names, tags):
    counts = {
        "Current applications": len(all_rows),
        "Need review": sum(r["needs_review"] for r in all_rows),
        "With rule issues": sum(r["issues"] > 0 for r in all_rows),
        "Undecided": sum(r["status"] == "undecided" for r in all_rows),
        "Booked": sum(r["status"] == "book_induction" for r in all_rows),
        "More info": sum(r["status"] == "more_info" for r in all_rows),
        "Declined": sum(r["status"] == "decline" for r in all_rows),
    }
    count_html = "".join(f'<div class="count"><span>{value}</span>{esc(name)}</div>' for name, value in counts.items())

    def options(name, choices):
        return "".join(f'<option value="{esc(value)}"{" selected" if filters.get(name) == value else ""}>{esc(label)}</option>'
                       for value, label in choices)

    area_choices = [("", "Any area")] + [(a, f"{a} ({n})") for a, n in area_names.items()]
    tag_choices = [("", "Any tag")] + [(t, t) for t in tags]
    filter_form = f"""<form class="filters" method="get" action="/">
<label>Search <input type="search" name="q" value="{esc(filters.get('q', ''))}" placeholder="name or id"></label>
<label>Needs review <select name="needs_review">{options("needs_review", [("", "Any"), ("yes", "Yes"), ("no", "No")])}</select></label>
<label>Area <select name="area">{options("area", area_choices)}</select></label>
<label>Rule issues <select name="rules">{options("rules", [("", "Any"), ("issues", "Has fail or unclear"), ("clean", "None")])}</select></label>
<label>Decision <select name="status">{options("status", [("", "Any")] + list(STATUS_LABELS.items()))}</select></label>
<label>Tag <select name="tag">{options("tag", tag_choices)}</select></label>
<button type="submit">Filter</button> <a href="/">Clear</a>
</form>"""

    body_rows = []
    for r in rows:
        review = '<span class="flag yes">Yes</span>' if r["needs_review"] else '<span class="flag no">No</span>'
        issues = f'<span class="issues">{r["issues"]}</span>' if r["issues"] else "0"
        body_rows.append(
            f"<tr><td>{app_link(r['id'])}</td><td>{esc(r['name'])}</td><td>{esc(', '.join(r['areas']))}</td>"
            f"<td>{esc(', '.join(r['tags']))}</td><td>{review}</td><td>{issues}</td>"
            f'<td><span class="status {esc(r["status"])}">{esc(STATUS_LABELS[r["status"]])}</span></td></tr>')
    table = ("<table class=\"list\"><thead><tr><th>Application</th><th>Name</th><th>Requested areas</th><th>Tags (draft)</th>"
             "<th>Needs review</th><th>Rule issues</th><th>Decision</th></tr></thead><tbody>"
             + "".join(body_rows) + "</tbody></table>") if rows else "<p>No applications match these filters.</p>"

    body = f"""<h1>Applications</h1>
<div class="counts">{count_html}</div>
{filter_form}
<p class="muted">Showing {len(rows)} of {len(all_rows)}. "Rule issues" counts fail or unclear checks, except the induction
check: a missing induction is normal for new people.</p>
{table}"""
    return layout("Applications", body)


# ---------------------------------------------------------------------------
# Detail page
# ---------------------------------------------------------------------------

def detail_page(app_id, application, draft, rule_rows, decision, history, replaces, area_names, form=None, error=""):
    notice = f'<div class="box warn" role="alert">{esc(error)}</div>' if error else ""
    body = f"""<p><a href="/">← All applications</a></p>
<h1>{esc(app_id)}</h1>
{_replaces_note(replaces)}
<div class="detail">
  <section class="panel">
    <h2>1. The application <span class="muted">(as submitted)</span></h2>
    {_application_html(application)}
  </section>
  <section class="panel">
    <h2>2. Rule checks <span class="muted">(done by code, not the model)</span></h2>
    {_rules_html(rule_rows, area_names)}
  </section>
  <section class="panel draft">
    {_draft_html(draft)}
  </section>
  <section class="panel decision">
    <h2>4. Your decision</h2>
    {_decision_html(app_id, decision, history, form or {})}
  </section>
</div>"""
    return layout(app_id, body, notice)


def _replaces_note(replaces):
    if not replaces:
        return ""
    return (f'<p class="muted">This is the latest submission from this person. It replaces: '
            f'{esc(", ".join(replaces))} (see <a href="/superseded">superseded</a>).</p>')


def _application_html(app):
    if not app:
        return "<p>The original application could not be found in the input folder.</p>"
    applicant = app.get("applicant") if isinstance(app.get("applicant"), dict) else {}
    availability = app.get("availability") if isinstance(app.get("availability"), dict) else {}

    rows = [
        ("Submitted", app.get("submitted_at")),
        ("Channel", app.get("channel")),
        ("Name", applicant.get("name")),
        ("Email", applicant.get("email")),
        ("Phone", applicant.get("phone")),
        ("Date of birth", applicant.get("date_of_birth")),
        ("Stated age", applicant.get("stated_age")),
        ("Guardian", _plain(app.get("guardian"))),
        ("Requested areas", ", ".join(map(str, app.get("requested_areas") or []))),
        ("Time zone", availability.get("timezone")),
        ("Availability windows", "; ".join(f"{w.get('day')} {w.get('from')}-{w.get('to')}"
                                           for w in availability.get("windows") or [] if isinstance(w, dict))),
        ("Availability notes", availability.get("notes")),
        ("Inductions on record", "; ".join(f"{i.get('induction')} on {i.get('completed_on')}"
                                           for i in app.get("inductions") or [] if isinstance(i, dict))),
        ("Emergency contact", _plain(app.get("emergency_contact"))),
    ]
    known = {"application_id", "submitted_at", "channel", "applicant", "guardian", "requested_areas",
             "availability", "experience", "project_idea", "inductions", "emergency_contact"}
    rows += [(key, _plain(value)) for key, value in app.items() if key not in known]  # anything unexpected

    table = "".join(f"<tr><th>{esc(label)}</th><td>{esc(value) if value not in (None, '') else EMPTY}</td></tr>"
                    for label, value in rows)
    return f"""<table class="fields">{table}</table>
<h3>Experience</h3>
<pre class="freetext">{esc(app.get("experience")) or '<span class="muted">(empty)</span>'}</pre>
<h3>Project idea</h3>
<pre class="freetext">{esc(app.get("project_idea")) or '<span class="muted">(empty)</span>'}</pre>"""


def _rules_html(rule_rows, area_names):
    if not rule_rows:
        return "<p>No rule results for this application.</p>"
    by_area = {}
    for row in rule_rows:
        by_area.setdefault(row["area_id"], []).append(row)
    parts = []
    for area_id, rows in by_area.items():
        lines = "".join(
            f'<tr class="result {esc(r["result"])}"><td>{esc(r["check"])}</td>'
            f'<td><span class="badge {esc(r["result"])}">{esc(RESULT_ICONS.get(r["result"], "?"))} {esc(r["result"])}</span></td>'
            f"<td>{esc(r['detail'])}</td></tr>" for r in rows)
        parts.append(f"<h3>{esc(area_id)} <span class=\"muted\">{esc(area_names.get(area_id, 'unknown area'))}</span></h3>"
                     f"<table class=\"rules\"><thead><tr><th>Check</th><th>Result</th><th>Detail</th></tr></thead><tbody>{lines}</tbody></table>")
    return "".join(parts)


def _draft_html(draft):
    if not draft:
        return "<h2>3. Draft</h2><p>No draft for this application.</p>"
    writer = draft.get("drafted_by", "")
    model = draft.get("model") or ("keyword rules" if writer == "offline" else "unknown model")

    def bullet_list(items):
        return "<ul>" + "".join(f"<li>{esc(item)}</li>" for item in items) + "</ul>" if items else '<p class="muted">None.</p>'

    areas = bullet_list([f"{a.get('area_id')}: {a.get('reason')}" for a in draft.get("suggested_areas", [])])
    evidence = ("<ul>" + "".join(f'<li><span class="muted">{esc(e.get("field"))}:</span> <q>{esc(e.get("quote"))}</q></li>'
                                 for e in draft.get("evidence", [])) + "</ul>") if draft.get("evidence") else '<p class="muted">None.</p>'
    review = "Yes" if draft.get("needs_review") else "No"
    return f"""<div class="banner" role="note">DRAFT — written by {esc(writer)} ({esc(model)}). Not a decision.</div>
<h2>3. Draft note for the reviewer</h2>
<p class="summary">{esc(draft.get("summary"))}</p>
<table class="fields">
<tr><th>Tags</th><td>{esc(", ".join(draft.get("tags", []))) or '<span class="muted">none</span>'}</td></tr>
<tr><th>Needs a person to read it</th><td>{review}</td></tr>
</table>
<h3>Review reasons</h3>{bullet_list(draft.get("review_reasons", []))}
<h3>Questions for staff</h3>{bullet_list(draft.get("questions_for_staff", []))}
<h3>Suggested areas (hints only)</h3>{areas}
<h3>Evidence quoted from the application</h3>{evidence}"""


def _decision_html(app_id, decision, history, form):
    if decision:
        current = (f'<p>Current decision: <span class="status {esc(decision["decision"])}">{esc(DECISIONS[decision["decision"]])}</span>'
                   f' by {esc(decision["staff_name"])} at {esc(decision["updated_at"])}'
                   + (f'<br>Reason: {esc(decision["reason"])}' if decision["reason"] else "") + "</p>")
    else:
        current = '<p>Current decision: <span class="status undecided">Undecided</span></p>'

    chosen = form.get("decision", "")
    radios = "".join(
        f'<label class="choice"><input type="radio" name="decision" value="{esc(value)}" required'
        f'{" checked" if chosen == value else ""}> {esc(label)}</label>' for value, label in DECISIONS.items())
    form_html = f"""<form method="post" action="/applications/{esc(quote(app_id, safe=""))}/decision" class="decision-form">
<fieldset><legend>Decision</legend>{radios}</fieldset>
<label>Reason <span class="muted" id="reason-hint">(required to decline, optional otherwise)</span>
<textarea name="reason" rows="3" maxlength="2000">{esc(form.get("reason", ""))}</textarea></label>
<label>Your name <input type="text" name="staff_name" id="staff_name" maxlength="100" required value="{esc(form.get("staff_name", ""))}"></label>
<button type="submit">Save decision</button>
</form>"""

    if history:
        rows = "".join(
            f"<tr><td>{esc(h['created_at'])}</td><td>{esc(h['staff_name'])}</td>"
            f"<td>{esc(DECISIONS.get(h['previous_decision'], 'Undecided'))} → {esc(DECISIONS.get(h['decision'], h['decision']))}</td>"
            f"<td>{esc(h['reason'])}</td></tr>" for h in reversed(history))
        history_html = ("<h3>History</h3><table class=\"history\"><thead><tr><th>When (UTC)</th><th>Who</th><th>Change</th>"
                        f"<th>Reason</th></tr></thead><tbody>{rows}</tbody></table>")
    else:
        history_html = '<h3>History</h3><p class="muted">No decisions yet.</p>'
    return current + form_html + history_html


def _plain(value):
    """A dict or list as readable text (still escaped later by esc)."""
    if value is None:
        return None
    if isinstance(value, dict):
        return ", ".join(f"{k}: {v}" for k, v in value.items() if v not in (None, ""))
    if isinstance(value, list):
        return "; ".join(map(str, value))
    return value


# ---------------------------------------------------------------------------
# Superseded, rejected, export
# ---------------------------------------------------------------------------

def superseded_page(rows, applications):
    if not rows:
        table = "<p>No superseded applications.</p>"
    else:
        lines = []
        for r in rows:
            app = applications.get(r["application_id"], {})
            applicant = app.get("applicant") if isinstance(app.get("applicant"), dict) else {}
            lines.append(f"<tr><td>{esc(r['application_id'])}</td><td>{esc(applicant.get('name', ''))}</td>"
                         f"<td>{esc(app.get('submitted_at', ''))}</td><td>{app_link(r['replaced_by'])}</td>"
                         f"<td>{esc(', '.join(map(str, app.get('requested_areas') or [])))}</td></tr>")
        table = ("<table class=\"list\"><thead><tr><th>Earlier application</th><th>Name</th><th>Submitted</th>"
                 "<th>Replaced by</th><th>Areas requested then</th></tr></thead><tbody>" + "".join(lines) + "</tbody></table>")
    body = f"""<h1>Superseded applications</h1>
<p class="muted">Earlier submissions from people who applied again. Only the latest one is reviewed. Read-only.</p>
{table}"""
    return layout("Superseded", body)


def rejected_page(rows):
    if not rows:
        table = "<p>No rejected lines.</p>"
    else:
        lines = "".join(f"<tr><td>{esc(r['line_number'])}</td><td>{esc(r['application_id']) or EMPTY}</td>"
                        f"<td>{esc(r['reason'])}</td></tr>" for r in rows)
        table = ("<table class=\"list\"><thead><tr><th>Line</th><th>Application id</th><th>Why it couldn't be used</th></tr></thead>"
                 f"<tbody>{lines}</tbody></table>")
    body = f"""<h1>Rejected lines</h1>
<p class="muted">Lines in applications.jsonl that couldn't be used. Read-only: fix the source and rerun the pipeline.</p>
{table}"""
    return layout("Rejected", body)


def export_page(decided_count, history_count):
    body = f"""<h1>Export</h1>
<div class="box">
<p><a class="button" href="/export/decisions.csv">Download decisions.csv</a> the latest decision for each application
({decided_count}): application_id, decision, reason, staff_name, decided_at.</p>
<p><a class="button" href="/export/decision_history.csv">Download decision_history.csv</a> every change ever made
({history_count} rows).</p>
</div>"""
    return layout("Export", body)
