# Changelog

All notable changes to this project are written down here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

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
