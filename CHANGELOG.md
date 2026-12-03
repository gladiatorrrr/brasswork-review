# Changelog

All notable changes to this project are written down here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- `tzdata` dependency so `zoneinfo` works on Windows.
- GitHub Actions workflow running the tests on Python 3.11 and 3.14.
- Project skeleton: `brasswork` package, `tests/` with a smoke test, README skeleton.
- `requirements.txt` with exact pinned versions (openai, python-dotenv, tzdata, fastapi, uvicorn, pytest).
- `.env.example` listing `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` with no values.
- `.gitignore` covering `.env`, virtual envs, the LLM cache and the review app database.
- `AI_LOG.md` draft.
- Provided data files copied unchanged into `data/` (checksums match the originals).
