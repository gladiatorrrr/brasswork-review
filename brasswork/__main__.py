"""Command line entry point: python -m brasswork --input data --output output [--offline]

Steps:
  1. load and validate applications.jsonl  -> rejected.csv
  2. find repeat applicants                -> superseded.csv
  3. check rules from areas.json           -> rule_checks.csv
  4. draft a note per current application  -> drafts.jsonl

With --offline nothing touches the network and no key is needed.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

from brasswork.drafts import build_draft, error_draft, evidence_fields, text_inputs
from brasswork.loader import load_applications
from brasswork.offline_drafter import draft_text
from brasswork.outputs import write_csv
from brasswork.repeats import find_superseded
from brasswork.rules import check_all, load_rules
from brasswork.schema import evidence_problems, validate_draft

LLM_SETTINGS = ["LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m brasswork", description="Brasswork application review pipeline.")
    parser.add_argument("--input", required=True, help="folder with applications.jsonl and areas.json")
    parser.add_argument("--output", required=True, help="folder to write the output files to (created if missing)")
    parser.add_argument("--offline", action="store_true", help="draft without a model: no network, no key")
    args = parser.parse_args(argv)

    started = time.perf_counter()
    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load and validate
    applications, rejected = load_applications(input_dir / "applications.jsonl")
    write_csv(output_dir / "rejected.csv", ["line_number", "application_id", "reason"], rejected)

    # 2. Repeat applicants
    current, superseded = find_superseded(applications)
    write_csv(output_dir / "superseded.csv", ["application_id", "replaced_by"], superseded)

    # 3. Rule checks
    rules = load_rules(input_dir / "areas.json")
    rule_rows = check_all(current, rules)
    write_csv(output_dir / "rule_checks.csv", ["application_id", "area_id", "check", "result", "detail"], rule_rows)

    # 4. Drafts, in the same order as the applications file
    use_offline = choose_offline(args.offline)
    rows_by_app = {}
    for row in rule_rows:
        rows_by_app.setdefault(row["application_id"], []).append(row)

    drafts = [draft_one(app, rows_by_app.get(app["application_id"], []), rules) for app in current]
    write_jsonl(output_dir / "drafts.jsonl", drafts)

    seconds = time.perf_counter() - started
    print(f"Lines read:   {len(applications) + len(rejected)}")
    print(f"Rejected:     {len(rejected)}")
    print(f"Superseded:   {len(superseded)}")
    print(f"Current:      {len(current)}")
    print(f"Rule rows:    {len(rule_rows)} (judged on {rules['as_of']}, slots in {rules['slot_timezone']})")
    print(f"Drafts:       {len(drafts)} ({'offline' if use_offline else 'model'})")
    print(f"Time taken:   {seconds:.2f} s")
    print(f"Output in:    {output_dir}")


def choose_offline(offline_flag):
    """Decide how to draft. For now (phase 5) every path drafts offline.

    The language model path arrives in phase 6. Until then, say clearly why we
    are drafting offline when --offline was not given.
    """
    if offline_flag:
        return True
    missing = [name for name in LLM_SETTINGS if not os.environ.get(name)]
    if missing:
        print(f"Note: {', '.join(missing)} not set, so drafting offline. "
              "Pass --offline to draft offline on purpose.", file=sys.stderr)
    else:
        print("Note: model drafting is not built yet, so drafting offline.", file=sys.stderr)
    return True


def draft_one(app, rule_rows, rules):
    """Draft one application. Any error becomes a placeholder draft instead of stopping the run."""
    app_id = app["application_id"]
    try:
        inputs = text_inputs(app)
        text_draft = draft_text(inputs["experience"], inputs["project_idea"], inputs["notes"], inputs["requested_areas"])
        draft = build_draft(app, rule_rows, rules, text_draft, drafted_by="offline", model="")

        problems = validate_draft(draft) + evidence_problems(draft["evidence"], evidence_fields(app))
        if problems:
            raise ValueError("; ".join(problems))
        return draft
    except Exception as error:  # one bad application must not stop the others
        print(f"Warning: drafting failed for {app_id}: {error}", file=sys.stderr)
        return error_draft(app_id, type(error).__name__)


def write_jsonl(path, records):
    """One JSON object per line, in the given order. Non-English text is kept as it is."""
    with open(path, "w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
