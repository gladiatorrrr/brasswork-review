# Brasswork Makerspace application review tool

Take-home task for the CMTPL AI and Data Science Internship 2027.

**The model drafts. A person decides.** The tool reads applications, checks them against
the makerspace rules (in plain Python, not with the model), drafts a short note for the
reviewer with a language model, and gives staff a small web app where they make the decision.

**Screen recording** of the review app in use (under 3 minutes): https://drive.google.com/file/d/1kq2Y0FkcuNhjTrHbA5diJS10c21Am6X4/view?usp=sharing

## Setup

Requires **Python 3.11+** (tested on 3.11 and 3.14). No features from Python 3.13 or later are used.

```bash
git clone <this repo>
cd <repo folder>
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then fill in the three LLM_* values (not needed for --offline)
```

## Run the pipeline

Run from the repository folder, with the virtual environment active.

### Offline (no model, no network, no key)

```bash
python -m brasswork --input data --output output --offline
```

`--input` is any folder containing `applications.jsonl` and `areas.json`; `--output` is created
if it doesn't exist. You should see a summary like:

```
Lines read:   210
Rejected:     4
Superseded:   1
Current:      205
Rule rows:    962 (judged on 2026-12-01, slots in Asia/Kolkata)
Drafts:       205 (offline)
Time taken:   1.20 s
Output in:    output
```

Offline drafts come from keyword rules (`drafted_by: "offline"`, `model: ""`).

### With a model

The model is reached through any **OpenAI-compatible chat completions API**. Settings come
only from environment variables, or from a `.env` file in the folder you run from (real
environment variables win over `.env`):

```bash
cp .env.example .env     # then fill in the values
python -m brasswork --input data --output output
```

| Variable | Required | Meaning |
|----------|----------|---------|
| `LLM_BASE_URL` | yes | e.g. `https://api.groq.com/openai/v1` (Groq), `http://localhost:11434/v1` (Ollama) |
| `LLM_MODEL` | yes | model name at that endpoint |
| `LLM_API_KEY` | yes | API key (any non-empty text for local runtimes that don't check it) |
| `LLM_MIN_INTERVAL_SECONDS` | no | wait at least this long between calls, for free-tier rate limits |
| `LLM_TIMEOUT_SECONDS` | no | request timeout in seconds (default 60) |
| `LLM_EXTRA_BODY` | no | JSON object added to every request for provider-specific options, e.g. `{"reasoning_effort": "low"}`. Nothing provider-specific is sent unless you set this. |

If any required variable is missing, the pipeline says so and drafts offline.

Useful options:

| Option | What it does |
|--------|--------------|
| `--limit N` | draft only the first N current applications with the model, the rest offline (cheap testing) |
| `--only APP-1,APP-2` | draft only these applications with the model, the rest offline |
| `--no-cache` | ignore cached model replies. Replies are cached in `<output>/.cache/llm/`, keyed by model, prompt version and the exact request, so reruns don't call the model again |

How a model call behaves:
- One call per application, temperature 0, asking for JSON (`response_format`; if the provider
  rejects that, the run continues without it).
- Rate limits, server errors and timeouts are retried up to 3 times with exponential backoff,
  honouring `Retry-After`. If a call still fails, or the reply isn't usable JSON after one repair
  attempt, that application gets the offline draft with `needs_review: true` and the reason.
- A bad key or unknown model stops model use for the rest of the run (no wasted calls).
- Every reply is checked in code: allowed tags only, evidence quotes must be exact copies,
  known areas only, no contact details or decision words in the summary or questions. Review
  flags from the offline rules are always kept: the model can add review reasons, never remove one.
- Per-application latency and token use go to `<output>/llm_calls.jsonl`.

### Output files

| File | Contents |
|------|----------|
| `rejected.csv` | `line_number, application_id, reason`: lines that can't be used (line numbers count from 1) |
| `superseded.csv` | `application_id, replaced_by`: earlier submissions from people who applied again |
| `rule_checks.csv` | `application_id, area_id, check, result, detail`: `area_open`, `age`, `induction`, `availability` per requested area; `pass` / `fail` / `unclear` |
| `drafts.jsonl` | one draft note per current application, in the schema from the brief |
| `llm_calls.jsonl` | model runs only: per application latency, tokens, cache hit, errors, the model's own review flag. The committed file is from a rerun, so most rows are cache hits; real call times are in `eval.md` |

## Run the review app

Run the pipeline first (offline or with a model), then:

```bash
python -m brasswork.app --input data --output output
```

It prints the address, by default **http://127.0.0.1:8000/** (this computer only; `--port` and
`--host` change it). Staff decisions are saved in `output/decisions.db` (SQLite, git-ignored;
`--db` to choose another file). The app reads the pipeline outputs and `applications.jsonl` and
never changes them; restart it after rerunning the pipeline.

The page is a React app. Its built files are committed in `brasswork/app/static/dist/`, so
running the app needs **only Python**. Node is needed only to change the frontend (see below).

What staff can do:
- **Applications list**: four overview cards (current, not decided yet, draft says "read the
  original", decided) that work as quick filters; a search box (name or id) and filters for area,
  rule checks, the draft's review flag, decision and channel. Filtering is done by the server.
  Each row shows the applicant, requested areas, an overall rule result (All pass, Needs
  induction, Unclear or Fail) with pass/fail/unclear counts for the checks other than the
  induction, the draft's tags and review flag, and the decision. "Needs induction" means every
  other check passes but no valid induction is on record yet; "All pass" includes the induction.
  An area that doesn't exist or is closed is shown as "not offered" and the result is for the
  other requested areas; if none of them can be booked, the result is Fail.
- **Detail page**: the application (free text and all other fields), the rule checks per area,
  the AI draft in a dashed amber box labelled "AI DRAFT · A suggestion only, not a decision",
  and the decision form. Previous / Next go through the filtered list.
- **Decide**: book an induction, mark as already inducted, ask for more information, or decline. Declining needs a reason
  (checked by the server). An optional note for other staff. The staff name is remembered in the
  browser. Changing a decision adds an entry to the history timeline; nothing is ever edited.
- **Rejected & superseded**: read-only lists of what the pipeline set aside and why.
- **Export**: the button in the top bar downloads `decisions.csv` (latest decision per
  application: `application_id, decision, reason, note, staff_name, decided_at`). The full
  history is at `/export/decision_history.csv`. Decision values are `book_induction`,
  `already_inducted`, `more_info`, `decline`.

Safety: the API sends applicant and draft text as JSON data, and React shows it as text (the
frontend never uses `dangerouslySetInnerHTML` or `innerHTML`; a test checks this). Some
applications contain HTML and JavaScript; they are shown, never run. Decision history is
append-only (database triggers refuse updates and deletes), and drafts are never stored in the
decisions database.

### Changing the frontend

Source is in `frontend/src/` (React 19, built with Vite). Needs Node 20+.

```bash
cd frontend
npm install
npm run dev      # http://localhost:5173, reloads on save; start the Python app on :8000 too
npm run build    # writes brasswork/app/static/dist/ (commit it)
```

## Run the evaluation

Measures the text drafter against `data/labelled_sample.jsonl` and writes `output/eval.md`.
Every number in it is computed by the script.

```bash
python -m brasswork.eval --labelled data/labelled_sample.jsonl --output output --offline   # no key, 1 run
python -m brasswork.eval --labelled data/labelled_sample.jsonl --output output             # model, 3 runs
```

| Option | Meaning |
|--------|---------|
| `--offline` | evaluate the offline keyword drafter (deterministic, so 1 run by default) |
| `--runs N` | repeat runs (default 3 with a model). Model runs never use the cache, so run-to-run variation is real |
| `--limit N` | only the first N samples |
| `--label NAME` | name for this result set (default `offline` or the model name) |
| `--yes` | don't ask before making model calls (it prints the call count and estimated time and asks first) |
| `--report-only` | rebuild `eval.md` from saved results without drafting |

Raw results are saved per label in `output/eval_runs/<label>.jsonl`. `eval.md` is rebuilt from all
of them, with a comparison table when there is more than one (e.g. offline vs Groq vs Ollama).
It reports tag exact match, micro and per-tag precision/recall/F1, `needs_review` accuracy and
confusion matrix (both the final flag and the model's own flag), failing cases, run-to-run
stability, latency (mean/median/p95/min/max), retries, fallbacks and tokens. Drafts where the
model failed and the offline drafter stepped in are counted as errors, not scored as model output.

## Run the tests

```bash
pytest
```

## Model used

- **Hosted (main):** `qwen/qwen3.8-27b` on Groq's OpenAI-compatible endpoint
  (`https://api.groq.com/openai/v1`), free tier. Settings: `LLM_EXTRA_BODY={"reasoning_effort":"none"}`
  (turns the model's thinking off: faster replies and clean JSON) and `LLM_MIN_INTERVAL_SECONDS=2`.
  The output files in `output/` come from this model with prompt v2.
  Only one model is used per run; switching means changing the three `LLM_*` values.
- **Local (bonus):** not done. The code works with a local runtime such as Ollama through the
  same three variables (see `.env.ollama.example`), but no local model was run or evaluated.

Free-tier limits seen: Groq allows a limited number of output tokens per minute (runs slow down
and retry; nothing is lost) and 200,000 tokens per day (one full run of 205 applications plus one
90-call eval is about the daily budget). Eval results are in `output/eval.md`.

The code is provider-neutral: any OpenAI-compatible endpoint works through the three variables.
Leave `LLM_EXTRA_BODY` unset for providers that don't support `reasoning_effort`.

## Repository layout

```
data/        the files we were sent (read-only, never edited)
brasswork/   the pipeline package
tests/       pytest tests
frontend/    React source for the review app (built into brasswork/app/static/dist/)
output/      pipeline output from a run with a model
```

## Other documents

- [DESIGN.md](DESIGN.md): how it works, what goes to the model, what is left to a person, limits
- [AI_LOG.md](AI_LOG.md): which AI tools were used, and where they were wrong
- [CHANGELOG.md](CHANGELOG.md)
