"""Read the pipeline's output files and the original applications. Read-only.

Nothing here is ever written back: drafts, rule results and applications are
shown to staff exactly as the pipeline produced them.
"""

import csv
import json
import sys
from pathlib import Path

from brasswork.loader import load_applications

REQUIRED_OUTPUTS = ["drafts.jsonl", "rule_checks.csv", "rejected.csv", "superseded.csv"]

# The induction check "fails" whenever no valid induction is on record, which is
# normal for new people (booking the induction is the point). So it is not
# counted as a rule issue in the list.
CHECKS_NOT_COUNTED_AS_ISSUES = {"induction"}


class ReviewData:
    """Everything the app shows, loaded once when it starts."""

    def __init__(self, input_dir, output_dir):
        self.input_dir = Path(input_dir)
        self.output_dir = Path(output_dir)
        self.applications = {}  # application_id -> original record (current and superseded)
        self.drafts = {}        # application_id -> draft
        self.current_ids = []   # current applications, in the pipeline's order
        self.rule_rows = {}     # application_id -> [rule_checks.csv rows]
        self.rejected = []
        self.superseded = []
        self.replaces = {}      # current id -> [earlier ids it replaced]
        self.area_names = {}

        self.missing = [name for name in REQUIRED_OUTPUTS if not (self.output_dir / name).is_file()]
        applications_file = self.input_dir / "applications.jsonl"
        if not applications_file.is_file():
            self.missing.append(str(applications_file))
        if self.missing:
            return

        records, _rejected = load_applications(applications_file)
        self.applications = {record["application_id"]: record for record in records}

        for draft in _read_jsonl(self.output_dir / "drafts.jsonl"):
            self.drafts[draft["application_id"]] = draft
            self.current_ids.append(draft["application_id"])

        for row in _read_csv(self.output_dir / "rule_checks.csv"):
            self.rule_rows.setdefault(row["application_id"], []).append(row)
        self.rejected = _read_csv(self.output_dir / "rejected.csv")
        self.superseded = _read_csv(self.output_dir / "superseded.csv")
        for row in self.superseded:
            self.replaces.setdefault(row["replaced_by"], []).append(row["application_id"])

        areas_file = self.input_dir / "areas.json"
        if areas_file.is_file():
            areas = json.loads(areas_file.read_text(encoding="utf-8")).get("areas", [])
            self.area_names = {a["area_id"]: a.get("name", a["area_id"]) for a in areas}

    def rule_issue_count(self, application_id):
        """How many checks are fail or unclear, not counting the induction check."""
        return sum(1 for row in self.rule_rows.get(application_id, [])
                   if row["result"] in ("fail", "unclear") and row["check"] not in CHECKS_NOT_COUNTED_AS_ISSUES)

    def applicant_name(self, application_id):
        applicant = self.applications.get(application_id, {}).get("applicant")
        return applicant.get("name", "") if isinstance(applicant, dict) else ""


def _read_jsonl(path):
    """JSON objects from a JSONL file; an unreadable line is skipped with a warning."""
    records = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            print(f"Warning: {path.name} line {number} is not valid JSON; skipped.", file=sys.stderr)
            continue
        if isinstance(record, dict) and record.get("application_id"):
            records.append(record)
    return records


def _read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))
