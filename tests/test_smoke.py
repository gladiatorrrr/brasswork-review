"""Smoke test: the package imports and the provided data files are present."""

from pathlib import Path

import brasswork

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_package_imports():
    assert brasswork.__doc__


def test_data_files_present():
    for name in ["applications.jsonl", "areas.json", "labelled_sample.jsonl"]:
        assert (DATA_DIR / name).is_file(), f"missing data/{name}"
