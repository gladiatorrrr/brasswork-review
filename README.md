# Brasswork Makerspace application review tool

Take-home task for the CMTPL AI and Data Science Internship 2027.

**The model drafts. A person decides.** The tool reads applications, checks them against
the makerspace rules (in plain Python, not with the model), drafts a short note for the
reviewer with a language model, and gives staff a small web app where they make the decision.

> Status: work in progress. Sections marked _TODO_ are filled in as each phase lands.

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

_Coming in phase 6._ Without `--offline`, the pipeline currently prints a note and drafts offline.

### Output files

| File | Contents |
|------|----------|
| `rejected.csv` | `line_number, application_id, reason`: lines that can't be used (line numbers count from 1) |
| `superseded.csv` | `application_id, replaced_by`: earlier submissions from people who applied again |
| `rule_checks.csv` | `application_id, area_id, check, result, detail`: `area_open`, `age`, `induction`, `availability` per requested area; `pass` / `fail` / `unclear` |
| `drafts.jsonl` | one draft note per current application, in the schema from the brief |

## Run the review app

_TODO (phase 8)_

## Run the evaluation

_TODO (phase 7)_

## Run the tests

```bash
pytest
```

## Model used

_TODO (phase 6 / 9)_

## Repository layout

```
data/        the files we were sent (read-only, never edited)
brasswork/   the pipeline package
tests/       pytest tests
output/      pipeline output from a run with a model
```

## Other documents

- [DESIGN.md](DESIGN.md): how it works and why (_TODO_)
- [AI_LOG.md](AI_LOG.md): which AI tools were used, and where they were wrong
- [CHANGELOG.md](CHANGELOG.md)
