"""The FastAPI app: routes for the list, detail, decision form, side lists and exports."""

import csv
import io
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from brasswork.app import pages
from brasswork.app.data import ReviewData
from brasswork.app.store import DecisionError, DecisionStore
from brasswork.schema import ALLOWED_TAGS

STATIC_DIR = Path(__file__).resolve().parent / "static"
FILTER_NAMES = ["q", "needs_review", "area", "rules", "status", "tag"]


def create_app(input_dir, output_dir, db_path):
    data = ReviewData(input_dir, output_dir)
    store = DecisionStore(db_path)
    app = FastAPI(title="Brasswork review", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def summary_rows():
        decisions = store.all_current()
        rows = []
        for app_id in data.current_ids:
            draft = data.drafts.get(app_id, {})
            application = data.applications.get(app_id, {})
            rows.append({
                "id": app_id,
                "name": data.applicant_name(app_id),
                "areas": [str(a) for a in application.get("requested_areas") or []],
                "tags": draft.get("tags", []),
                "needs_review": bool(draft.get("needs_review")),
                "issues": data.rule_issue_count(app_id),
                "status": decisions[app_id]["decision"] if app_id in decisions else "undecided",
            })
        return rows

    @app.get("/", response_class=HTMLResponse)
    def list_applications(request: Request):
        if data.missing:
            return HTMLResponse(pages.missing_outputs_page(data), status_code=503)
        filters = {name: request.query_params.get(name, "").strip() for name in FILTER_NAMES}
        all_rows = summary_rows()
        rows = [r for r in all_rows if matches(r, filters)]
        return pages.list_page(rows, all_rows, filters, data.area_names, ALLOWED_TAGS)

    @app.get("/applications/{app_id}", response_class=HTMLResponse)
    def application_detail(app_id: str):
        if data.missing:
            return HTMLResponse(pages.missing_outputs_page(data), status_code=503)
        if app_id not in data.drafts:
            return HTMLResponse(pages.error_page("Not found", f"No current application {app_id}."), status_code=404)
        return render_detail(app_id)

    @app.post("/applications/{app_id}/decision", response_class=HTMLResponse)
    async def save_decision(app_id: str, request: Request):
        if data.missing or app_id not in data.drafts:
            return HTMLResponse(pages.error_page("Not found", f"No current application {app_id}."), status_code=404)
        # Read the form ourselves (standard library), so no extra form-parsing package is needed.
        body = (await request.body()).decode("utf-8", errors="replace")
        form = {key: values[0] for key, values in parse_qs(body, keep_blank_values=True).items()}
        try:
            store.record(app_id, form.get("decision"), form.get("reason"), form.get("staff_name"))
        except DecisionError as error:
            # Show the form again with what was typed and the problem, with status 400.
            return HTMLResponse(render_detail(app_id, form=form, error=str(error)), status_code=400)
        return RedirectResponse(f"/applications/{app_id}", status_code=303)

    def render_detail(app_id, form=None, error=""):
        return pages.detail_page(
            app_id, data.applications.get(app_id), data.drafts.get(app_id), data.rule_rows.get(app_id, []),
            store.current(app_id), store.history(app_id), data.replaces.get(app_id, []), data.area_names,
            form=form, error=error)

    @app.get("/superseded", response_class=HTMLResponse)
    def superseded():
        if data.missing:
            return HTMLResponse(pages.missing_outputs_page(data), status_code=503)
        return pages.superseded_page(data.superseded, data.applications)

    @app.get("/rejected", response_class=HTMLResponse)
    def rejected():
        if data.missing:
            return HTMLResponse(pages.missing_outputs_page(data), status_code=503)
        return pages.rejected_page(data.rejected)

    @app.get("/export", response_class=HTMLResponse)
    def export():
        return pages.export_page(len(store.all_current()), len(store.all_history()))

    @app.get("/export/decisions.csv")
    def export_decisions():
        rows = [{"application_id": d["application_id"], "decision": d["decision"], "reason": d["reason"],
                 "staff_name": d["staff_name"], "decided_at": d["updated_at"]} for d in store.all_current().values()]
        return csv_response("decisions.csv", ["application_id", "decision", "reason", "staff_name", "decided_at"], rows)

    @app.get("/export/decision_history.csv")
    def export_history():
        columns = ["id", "application_id", "previous_decision", "decision", "reason", "staff_name", "created_at"]
        return csv_response("decision_history.csv", columns, store.all_history())

    return app


def matches(row, filters):
    """True if a list row passes every filter that is set."""
    q = filters["q"].lower()
    if q and q not in row["id"].lower() and q not in row["name"].lower():
        return False
    if filters["needs_review"] == "yes" and not row["needs_review"]:
        return False
    if filters["needs_review"] == "no" and row["needs_review"]:
        return False
    if filters["area"] and filters["area"] not in row["areas"]:
        return False
    if filters["rules"] == "issues" and row["issues"] == 0:
        return False
    if filters["rules"] == "clean" and row["issues"] > 0:
        return False
    if filters["status"] and row["status"] != filters["status"]:
        return False
    if filters["tag"] and filters["tag"] not in row["tags"]:
        return False
    return True


def csv_response(filename, columns, rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return Response(buffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
