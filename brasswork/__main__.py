"""Command line entry point: python -m brasswork --input data --output output [--offline]

The pipeline grows phase by phase. Right now it loads, validates, finds repeat applicants and runs the rule checks.
"""

import argparse
from pathlib import Path

from brasswork.loader import load_applications
from brasswork.outputs import write_csv
from brasswork.repeats import find_superseded
from brasswork.rules import check_all, load_rules


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m brasswork", description=__doc__)
    parser.add_argument("--input", required=True, help="folder with applications.jsonl and areas.json")
    parser.add_argument("--output", required=True, help="folder to write the output files to (created if missing)")
    parser.add_argument("--offline", action="store_true", help="draft without a model: no network, no key")
    args = parser.parse_args(argv)

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    applications, rejected = load_applications(input_dir / "applications.jsonl")
    write_csv(output_dir / "rejected.csv", ["line_number", "application_id", "reason"], rejected)

    current, superseded = find_superseded(applications)
    write_csv(output_dir / "superseded.csv", ["application_id", "replaced_by"], superseded)

    rules = load_rules(input_dir / "areas.json")
    rule_rows = check_all(current, rules)
    write_csv(output_dir / "rule_checks.csv", ["application_id", "area_id", "check", "result", "detail"], rule_rows)

    print(f"Read {len(applications) + len(rejected)} lines: {len(applications)} usable, {len(rejected)} rejected.")
    print(f"{len(superseded)} earlier submissions superseded; {len(current)} current applications.")
    print(f"{len(rule_rows)} rule check rows written (judged on {rules['as_of']}, slots in {rules['slot_timezone']}).")


if __name__ == "__main__":
    main()
