"""Command line entry point: python -m brasswork --input data --output output [--offline]

The pipeline grows phase by phase. Right now it only loads and validates.
"""

import argparse
from pathlib import Path

from brasswork.loader import load_applications
from brasswork.outputs import write_csv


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

    print(f"Read {len(applications) + len(rejected)} lines: {len(applications)} usable, {len(rejected)} rejected.")


if __name__ == "__main__":
    main()
