"""The FastAPI app: a small JSON API, the CSV exports, and the built React frontend.

Routes
  GET  /                                   the frontend (brasswork/app/static/dist/index.html)
  GET  /api/meta                           counts, filter options, which model wrote the drafts
  GET  /api/applications?q=&area=&...      the filtered list (filtering is done here, on the server)
  GET  /api/applications/{id}              one application: fields, rule checks, draft, decision, history
  POST /api/applications/{id}/decision     record a staff decision (JSON body)
  GET  /api/excluded                       rejected lines and superseded applications
  GET  /export/decisions.csv               latest decision per application
  GET  /export/decision_history.csv        every decision ever recorded

Errors come back as {"detail": "message"} with a 4xx/5xx status; the frontend
shows that message.
"""

import csv
import io
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from brasswork.app import api
from brasswork.app.data import ReviewData
from brasswork.app.store import DecisionError, DecisionStore
from brasswork.schema import ALLOWED_TAGS

DIST_DIR = Path(__file__).resolve().parent / "static" / "dist"
FILTER_NAMES = ["q", "area", "rules", "review", "decision", "channel"]

NOT_BUILT_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Brasswork review</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 40rem; margin: 3rem auto">
<h1>The frontend has not been built</h1>
<p>The built files should be in <code>brasswork/app/static/dist/</code>. Build them with:</p>
<pre>cd frontend
npm install
npm run build</pre>
</body></html>"""


def create_app(input_dir, output_dir, db_path):
    data = ReviewData(input_dir, output_dir)
    store = DecisionStore(db_path)
    app = FastAPI(title="Brasswork review", docs_url=None, redoc_url=None)

    def require_outputs():
        """Stop with a clear message if the pipeline hasn't been run yet."""
        if data.missing:
            raise HTTPException(503, "Pipeline outputs not found: " + ", ".join(data.missing)
                                + f". Run: python -m brasswork --input {data.input_dir} --output {data.output_dir} --offline"
                                + " and restart the app.")

    def require_current(app_id):
        require_outputs()
        if app_id not in data.drafts:
            raise HTTPException(404, f"No current application {app_id}.")

    # --- JSON API -------------------------------------------------------------

    @app.get("/api/meta")
    def get_meta():
        require_outputs()
        rows = api.list_rows(data, store.all_current())
        return api.meta(data, rows, ALLOWED_TAGS)

    @app.get("/api/applications")
    def get_applications(request: Request):
        require_outputs()
        filters = {name: request.query_params.get(name, "").strip() for name in FILTER_NAMES}
        rows = api.list_rows(data, store.all_current())
        shown = [row for row in rows if api.matches(row, filters)]
        return {"total": len(rows), "rows": shown}

    @app.get("/api/applications/{app_id}")
    def get_application(app_id: str):
        require_current(app_id)
        return api.detail(data, app_id, store.current(app_id), store.history(app_id))

    @app.post("/api/applications/{app_id}/decision")
    async def post_decision(app_id: str, request: Request):
        require_current(app_id)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "The request body must be JSON.")
        if not isinstance(body, dict):
            raise HTTPException(400, "The request body must be a JSON object.")
        try:
            store.record(app_id, body.get("decision"), body.get("reason"), body.get("staff_name"), body.get("note"))
        except DecisionError as error:
            raise HTTPException(400, str(error))
        return {"decision": store.current(app_id), "history": store.history(app_id)}

    @app.get("/api/excluded")
    def get_excluded():
        require_outputs()
        return api.excluded(data)

    # --- CSV exports ----------------------------------------------------------

    @app.get("/export/decisions.csv")
    def export_decisions():
        rows = [{"application_id": d["application_id"], "decision": d["decision"], "reason": d["reason"],
                 "note": d["note"], "staff_name": d["staff_name"], "decided_at": d["updated_at"]}
                for d in store.all_current().values()]
        columns = ["application_id", "decision", "reason", "note", "staff_name", "decided_at"]
        return csv_response("decisions.csv", columns, rows)

    @app.get("/export/decision_history.csv")
    def export_history():
        columns = ["id", "application_id", "previous_decision", "decision", "reason", "note", "staff_name", "created_at"]
        return csv_response("decision_history.csv", columns, store.all_history())

    # --- the frontend -----------------------------------------------------------

    if (DIST_DIR / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")

    @app.get("/", response_class=HTMLResponse)
    def frontend():
        index = DIST_DIR / "index.html"
        if not index.is_file():
            return HTMLResponse(NOT_BUILT_PAGE, status_code=503)
        return FileResponse(index)

    return app


def csv_response(filename, columns, rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return Response(buffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
