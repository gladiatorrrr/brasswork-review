# Changelog

All notable changes to this project are written down here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added (phase 3: repeat applicants)
- `brasswork/repeats.py`: finds people who applied more than once and writes earlier
  submissions to `superseded.csv` (`application_id, replaced_by`).
  - Same person = same normalised name AND (same normalised email OR same date of birth OR
    same phone by last 10 digits). A shared email/phone with a different name is not merged.
  - Groups are transitive (union-find). `replaced_by` is always the latest submission.
  - Latest = latest `submitted_at` compared as real moments in time (offsets respected). If any
    timestamp in a group is missing, unparseable or has no offset, or two are tied, the later line wins.
- Pipeline now writes `superseded.csv` and prints the number of current applications.
- 17 tests for normalising, grouping and ordering.

### Added (phase 2: loader)
- `brasswork/loader.py`: reads `applications.jsonl` line by line and writes unusable lines to
  `rejected.csv` (`line_number, application_id, reason`). Handles broken or truncated JSON,
  non-object JSON, blank lines, invalid UTF-8, a byte order mark, missing id/name, no email and
  no phone, no or malformed requested areas, exact duplicate lines and repeated application ids.
  All problems of a line are listed together. Never stops on a bad line.
- `brasswork/text.py`: `clean_text` trims text and removes invisible characters (zero-width spaces etc.).
- `python -m brasswork --input ... --output ... [--offline]` entry point (loading only, for now).
- 21 loader tests.

### Added (phase 1: setup)
- `tzdata` dependency so `zoneinfo` works on Windows.
- GitHub Actions workflow running the tests on Python 3.11 and 3.14.
- Project skeleton: `brasswork` package, `tests/` with a smoke test, README skeleton.
- `requirements.txt` with exact pinned versions (openai, python-dotenv, tzdata, fastapi, uvicorn, pytest).
- `.env.example` listing `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` with no values.
- `.gitignore` covering `.env`, virtual envs, the LLM cache and the review app database.
- `AI_LOG.md` draft.
- Provided data files copied unchanged into `data/` (checksums match the originals).
