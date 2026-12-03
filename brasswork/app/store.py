"""Staff decisions in SQLite. This database holds ONLY what staff decide.

Two tables:
  decisions          the current decision per application (one row each)
  decision_history   every decision ever recorded, append-only

Drafts are never stored here. Triggers make history rows impossible to change
or delete, even by mistake.
"""

import sqlite3
from datetime import datetime, timezone

DECISIONS = {
    "book_induction": "Book an induction",
    "more_info": "Ask for more information",
    "decline": "Decline",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    application_id TEXT PRIMARY KEY,
    decision       TEXT NOT NULL,
    reason         TEXT NOT NULL DEFAULT '',
    staff_name     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decision_history (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id    TEXT NOT NULL,
    decision          TEXT NOT NULL,
    reason            TEXT NOT NULL DEFAULT '',
    staff_name        TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    previous_decision TEXT
);

CREATE TRIGGER IF NOT EXISTS history_no_update BEFORE UPDATE ON decision_history
BEGIN SELECT RAISE(ABORT, 'decision_history is append-only'); END;

CREATE TRIGGER IF NOT EXISTS history_no_delete BEFORE DELETE ON decision_history
BEGIN SELECT RAISE(ABORT, 'decision_history is append-only'); END;
"""


class DecisionError(ValueError):
    """A decision that breaks the rules (unknown value, missing reason, ...)."""


class DecisionStore:
    def __init__(self, db_path):
        self.db_path = str(db_path)
        conn = self._connect()
        try:
            conn.executescript(SCHEMA)
        finally:
            conn.close()

    def _connect(self):
        # A new connection per operation: simple, and safe with the web server's threads.
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def record(self, application_id, decision, reason, staff_name):
        """Validate and save a decision: update the current one and add a history row."""
        decision = (decision or "").strip()
        reason = (reason or "").strip()
        staff_name = (staff_name or "").strip()
        if decision not in DECISIONS:
            raise DecisionError(f"Unknown decision {decision!r}. Choose one of: {', '.join(DECISIONS)}.")
        if decision == "decline" and not reason:
            raise DecisionError("A reason is required to decline.")
        if not staff_name:
            raise DecisionError("Please enter your name.")
        if len(reason) > 2000 or len(staff_name) > 100:
            raise DecisionError("Reason (2000) or name (100) is too long.")

        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        conn = self._connect()
        try:
            with conn:  # one transaction: both writes happen, or neither
                previous = conn.execute("SELECT decision FROM decisions WHERE application_id = ?",
                                        (application_id,)).fetchone()
                conn.execute(
                    "INSERT INTO decision_history (application_id, decision, reason, staff_name, created_at, previous_decision)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (application_id, decision, reason, staff_name, now, previous["decision"] if previous else None))
                conn.execute(
                    "INSERT INTO decisions (application_id, decision, reason, staff_name, updated_at) VALUES (?, ?, ?, ?, ?)"
                    " ON CONFLICT(application_id) DO UPDATE SET decision = excluded.decision, reason = excluded.reason,"
                    " staff_name = excluded.staff_name, updated_at = excluded.updated_at",
                    (application_id, decision, reason, staff_name, now))
        finally:
            conn.close()

    def current(self, application_id):
        rows = self._fetch("SELECT * FROM decisions WHERE application_id = ?", (application_id,))
        return rows[0] if rows else None

    def history(self, application_id):
        return self._fetch("SELECT * FROM decision_history WHERE application_id = ? ORDER BY id", (application_id,))

    def all_current(self):
        rows = self._fetch("SELECT * FROM decisions ORDER BY application_id")
        return {row["application_id"]: row for row in rows}

    def all_history(self):
        return self._fetch("SELECT * FROM decision_history ORDER BY id")

    def _fetch(self, sql, params=()):
        """Run a read query and return a list of dicts. The connection is always closed."""
        conn = self._connect()
        try:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]
        finally:
            conn.close()
