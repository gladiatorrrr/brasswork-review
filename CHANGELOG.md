# Changelog

All notable changes to this project are written down here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Dashboard page (`#/`): four gradient overview cards that open the filtered list, applications by
  area, a decisions donut, overall rule check results, undecided applications that need a closer
  look, and what the pipeline set aside. Counted in the browser from the existing API; no backend change.
- Left sidebar with Dashboard, Applications and Rejected & superseded; on phones it slides in from
  a menu button (Escape or a click outside closes it).
- Light/dark mode toggle in the top bar (light by default, remembered in the browser).

- New overall rule result **Needs induction** (purple): every other check passes but no valid
  induction is on record yet. "All pass" now includes the induction. New list filter for it, and it
  is shown on the dashboard's rule check bar.
- New staff decision **Already inducted** (`already_inducted`, purple) next to "Book an induction".
  The decision options are now a 2×2 grid. It is exported in `decisions.csv` like the others.

### Changed
- An area that doesn't exist or is closed no longer makes the whole application Fail when the
  applicant also asked for an area that can be booked: it is shown as "not offered" and the result
  is for the other areas (e.g. APP-33641 asks for ELEC and the unknown ROBOTICS: now Needs induction
  for ELEC instead of Fail). If no requested area can be booked, the result is still Fail.
  `rule_checks.csv` is unchanged; only the app's summary of it changed.
- The applications list moved to `#/applications` and no longer shows the overview cards.
- Restyled: pink accent with pink/purple/blue/orange gradients, Inter or system font, a
  4/8/12/16/24/32 px spacing scale, 8 px radius on inputs and buttons, 12 px on cards, subtle borders,
  one focus outline for keyboard use, grey placeholders while dashboard charts load.

## [1.0.0] - 2026-12-06

### Added (outputs)
- `output/` from a full run with Groq `qwen/qwen3.8-27b`, prompt v2: 205 of 205 drafts by the model;
  `eval.md` and `eval_runs/` with offline and Groq prompt v1 and v2 results.

### Added (docs)
- `DESIGN.md`: how it works, what is sent to the model and why, what is left to a person, what it does not handle.

### Changed (prompt v2)
- Clearer tag rules in the model prompt: a tag needs a direct mention; one-line meanings for
  `repair`, `electronics` and `software`; "here I only want X" tags only X. `PROMPT_VERSION` is `v2`.

### Changed (review app frontend)
- The review app is now a React single-page app (`frontend/`, built with Vite into
  `brasswork/app/static/dist/`, which is committed so running it needs Python only).
- FastAPI serves a JSON API (`/api/meta`, `/api/applications`, `/api/applications/{id}`,
  `/api/applications/{id}/decision`, `/api/excluded`); filtering stays on the server. Errors come
  back as `{"detail": ...}` and are shown in the page.
- New look: overview cards that act as filters, status pills with icons, a two-column detail page
  (one column under 960px), previous/next through the filtered list, decision option cards and a
  history timeline. Routing by URL hash, so back and refresh work.
- New filters: rule result (any fail / any unclear / all pass) and channel.

### Added
- Optional decision `note` for other staff, stored with each decision and history entry and
  exported in `decisions.csv`. Older databases get the column added on start.

### Removed
- Server-rendered HTML pages (`brasswork/app/pages.py`) and their CSS/JS.

### Fixed
- Eval: stability only counts samples with 2+ successful runs ("not measurable" otherwise); per-run exact
  match shows its draft count; new "Same samples only" table compares each model with offline on the
  samples the model actually drafted; saved rows keep evidence and summary.
- `.gitignore` ignores every `.env.*` file except the committed examples.

### Added
- `.env.ollama.example` for running the drafter on a local Ollama model.

### Added (phase 8: review web app)
- `python -m brasswork.app --input data --output output`: FastAPI app on 127.0.0.1:8000, server-rendered
  HTML with plain CSS/JS (no build step, no extra dependencies).
- List with counts and filters (search, needs review, area, rule issues, decision status, tag); read-only
  superseded and rejected lists.
- Detail page with separate sections for the application, rule checks (icon + word + detail), the draft
  (bannered "DRAFT ... Not a decision.") and the decision form with current decision and history.
- Decisions in SQLite (`decisions` + append-only `decision_history`, enforced by triggers); server-side
  validation (known decision, reason required to decline, staff name required).
- Export `decisions.csv` and `decision_history.csv`.
- All data HTML-escaped; clear message when pipeline outputs are missing.
- 17 tests with FastAPI's TestClient, including a script-injection application.
- `tests/test_python311_compat.py`: catches f-strings that only Python 3.12+ accepts (runs on 3.12+).
- CI reports every Python version even if one fails (`fail-fast: false`).

### Added (phase 7: evaluation)
- `python -m brasswork.eval`: runs the text drafter (offline or model, same code as the pipeline) on the
  labelled sample and writes `output/eval.md`: tag exact match, micro and per-tag P/R/F1,
  `needs_review` accuracy and confusion matrix for the final flag and the model's own flag, failing
  cases, run-to-run stability, latency, retries, fallbacks (counted as errors) and tokens.
- Raw per-sample, per-run results saved to `output/eval_runs/<label>.jsonl`; `eval.md` compares every
  saved label side by side. `--report-only` rebuilds the report without drafting.
- Model evals bypass the cache, print the call count and estimated time, and ask before starting (`--yes` to skip).
- Automatic notes on labels that look inconsistent with similar samples (scores still use the labels as given).
- `brasswork/metrics.py` with tests on small hand-made inputs.

### Fixed
- A 400 error no longer switches off JSON mode for the rest of the run unless removing
  `response_format` actually fixed it (a bad `LLM_EXTRA_BODY` option also gives a 400).

### Changed
- Hosted runs use `reasoning_effort: low` via `LLM_EXTRA_BODY` (README explains the speed check).

### Added (phase 6: model drafter)
- `brasswork/llm_drafter.py`: drafts the text layer through any OpenAI-compatible chat API, set by
  `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` (env vars or `.env`). Optional `LLM_MIN_INTERVAL_SECONDS`,
  `LLM_TIMEOUT_SECONDS`, `LLM_EXTRA_BODY`.
  - Sends only experience, project idea, availability notes and requested area ids/names (plus the
    allowed tags and area list in the system prompt). No personal details, no application id, no
    rule results. Fields over 2,000 characters are cut and flagged.
  - Applicant text is wrapped as JSON data; the system prompt says it is untrusted.
  - temperature 0, JSON mode with automatic fallback if the provider rejects it, retries with
    exponential backoff and `Retry-After` on 429/5xx/timeouts, one repair attempt for bad JSON,
    offline fallback with `needs_review: true` when a call fails. A bad key or unknown model
    disables the model for the rest of the run.
  - Every reply is checked: allowed tags only, exact-copy evidence, known areas, no contact
    details or decision words. Offline review flags are always kept (the model can't remove one).
  - Replies cached on disk by hash of model + prompt version + request; per-call log in `llm_calls.jsonl`.
- CLI options `--limit N`, `--only ID,ID`, `--no-cache`.
- 32 tests with a fake client (no network): bad JSON, invented tag, fake quote, contact details,
  decision words, injection, 429 then success, 3 failures, response_format rejected, truncation,
  cache, call log, `--limit` and `--only`.

### Changed
- Model review reasons are filtered for contact details only (they may quote decision words when
  describing an injection); duplicate evidence is listed once; area reason punctuation tidied.
- Model failures record the HTTP status and the provider's own error message (some providers send errors
  as a JSON list, which the `openai` library reports only as `Error code: 503`).
- `.env.example` lists the optional variables (commented out, no values).
- `build_draft` uses the model's checked summary, area suggestions and questions when present.

## [0.1.0] - 2026-12-03
The pipeline works end to end in offline mode.

### Added (phase 5: offline drafter and full CLI)
- `python -m brasswork --input <folder> --output <folder> [--offline]` runs load -> superseded ->
  rule checks -> drafts and prints a summary (lines, rejected, superseded, current, drafts, time).
  Without `--offline` it says why it is drafting offline (the model path comes in phase 6).
  Offline mode never imports the `openai` client and makes no network calls.
- `brasswork/offline_drafter.py`: text-only drafter. Keyword lists per tag in one dict, whole-word
  matching, simple negation (refusals like "don't want", and "only want" clauses). Flags for
  review: empty or placeholder text, possibly non-English, no words, health, legal/financial
  circumstances, questions for staff, instructions to an AI or fake staff notes, HTML markup,
  very long or repetitive text. Evidence quotes are slices of the original field.
- `brasswork/drafts.py`: application layer on top of the text draft: `suggested_areas` (from tags,
  noting requested/closed), `questions_for_staff` (from rule results), rule-based review reasons
  prefixed `Rule check:`. One failing application gets a placeholder draft; the run continues.
- `brasswork/schema.py`: `validate_draft` (exact drafts.jsonl schema) and `evidence_problems`
  (quotes must be exact copies), both reused by the model path in phase 6.
- 46 tests for the drafter, the application layer, the schema and the CLI (including a
  no-network test and a check that `openai` is never imported offline).

### Added (phase 4: rule checks)
- `brasswork/rules.py`: checks every current application against `areas.json` and writes
  `rule_checks.csv` (`application_id, area_id, check, result, detail`). Pure code, no model.
  `as_of` and `slot_timezone` are read from `areas.json`.
  - `area_open`: unknown or closed areas fail and get no other rows.
  - `age`: age on `as_of` from date of birth; missing/invalid/future DOB or a disagreeing
    `stated_age` is `unclear`; under `min_age` fails; under `guardian_below` needs a guardian with a name.
  - `induction`: valid until the same calendar day one year later (that day is expired;
    29 Feb expires on 28 Feb). Future or unparseable dates are `unclear`.
  - `availability`: windows and slots become real datetimes in the week containing `as_of`
    (zoneinfo, so DST is right), windows ending at 00:00 or before their start cross midnight,
    neighbouring weeks are compared too, and 60+ minutes of overlap passes. Missing/invalid
    time zone, no windows or unreadable windows are `unclear`. The detail names the best overlap.
- 43 rule tests.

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
