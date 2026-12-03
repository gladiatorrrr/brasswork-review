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

_In progress: currently writes `rejected.csv`, `superseded.csv` and `rule_checks.csv`. Drafting arrives in phase 5._

```bash
python -m brasswork --input data --output output            # with a model
python -m brasswork --input data --output output --offline  # no network, no key
```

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
