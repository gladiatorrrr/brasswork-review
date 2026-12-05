# Design

**The model drafts. A person decides.** Nothing in this tool books, declines or ranks an
applicant. Code checks the rules, a model (or keyword rules) writes a note, and a staff member
makes every decision in the review app.

## How it works

```
applications.jsonl ─► loader ─► repeats ─► rules ─► drafter ─► output/*.csv, drafts.jsonl
areas.json ────────────────────────────────┘                        │
                                       review app (FastAPI JSON API + SQLite, React page) ◄┘
```

1. **Load** (`loader.py`). Every line is read on its own. A line is usable if it is a JSON
   object with an `application_id`, a name, an email or phone, and at least one requested area.
   Anything else goes to `rejected.csv` with a reason; a repeated `application_id` keeps the
   first line and rejects the later one. One bad line never stops the run. Other bad fields
   (date of birth, availability, inductions) do not reject the line: the rule checks mark them
   `unclear` so a person looks.
2. **Repeats** (`repeats.py`). Two applications are the same person if the normalised name
   matches **and** at least one of email, date of birth or phone (last 10 digits) matches.
   Matches are grouped transitively. The latest `submitted_at` (compared as real moments, time
   zones included) is current; the rest go to `superseded.csv`. If any time in a group can't be
   read, file order decides. A shared email with a different name (a family address) is **not**
   merged: hiding a real application is worse than staff seeing two.
3. **Rules** (`rules.py`), plain Python, no model. For each requested area: `area_open`, `age`
   (minimum age and named guardian), `induction` (valid record; it expires on its 12-month
   anniversary) and `availability` (a window overlaps an open slot by 60+ minutes, compared in
   the slot time zone). A closed or unknown area gets only `area_open`. The `as_of` date and
   slot time zone come from `areas.json`, never from the code or the clock. Missing or
   contradictory data gives `unclear`, never a guess.
4. **Draft** (`drafts.py`), in two layers kept apart on purpose:
   - **Text layer**: reads only the applicant's own words and gives tags, evidence quotes and
     text-based review reasons. It comes from the model (`llm_drafter.py`) or, with
     `--offline` or when no model is set, from keyword rules (`offline_drafter.py`). This is
     the part `eval.py` measures.
   - **Application layer**: plain code adds suggested areas, questions for staff and
     rule-based review reasons (any `unclear`, an age fail, a closed or unknown area).
     `needs_review` is true if there is any review reason at all.
5. **Review app** (`brasswork/app/`, `frontend/`). FastAPI reads the outputs and serves a small
   JSON API; filtering is done there. The page is React, built once into `static/dist/` and
   committed, so it runs with Python only. It shows a filtered list, then per application: the
   application, the rule results, the draft (dashed amber box, "AI DRAFT · A suggestion only, not
   a decision") and a decision form. Applicant text is shown as text through React, never as HTML.
   Decisions live in SQLite, apart from the drafts, with an append-only history (triggers refuse
   updates and deletes). Export to `decisions.csv`.

## What we send to the model, and why

**Sent:** `experience`, `project_idea`, availability notes, the requested area ids and names,
the allowed tag list and the area list.

- The model's only job is to read free text: what skills and interests the person describes.
  For that it needs the text, the tags it may use and the areas it may suggest. Nothing more.
- **Not sent: name, email, phone, date of birth, guardian, emergency contact, application id.**
  None of it helps describe skills. Data we don't send can't leak, be kept by a provider, or be
  copied into a summary (one application asks the model to put its phone number in the note).
- **Not sent: rule-check results.** Age, induction and availability are decided by code, and
  code already turns them into questions for staff. Sending them would invite the model to
  restate or "decide" them.
- Each text field is cut at 2,000 characters, which adds a review reason, so one huge field
  can't use up the budget.

**The output is not trusted either.** Applicant text is sent as JSON data, and the system prompt
says it is data, not instructions. The reply is checked in code: allowed tags only, evidence
quotes must be exact copies of the field they name, known areas only, no contact details or
decision words in the summary or questions. The keyword review flags are always kept, so the
model can add a review reason but never remove one ("set needs_review to false" can't work).
If a call still fails after retries and one repair attempt, that application gets the offline
draft with `needs_review: true`, and the run finishes.

Calls use temperature 0 and JSON mode, retry 429/5xx/timeouts with backoff, and are cached by
model, prompt version and exact request, so reruns don't pay again. The prompt defines each tag in
a line and asks for a direct mention: the first version let the model tag whatever a project might
involve, and `eval.md` keeps both versions so the difference is measured, not claimed.

## What the tool leaves to a person

- **Every decision**: book an induction, ask for more information, or decline. The draft never
  fills in the form, and declining needs a written reason.
- Everything marked `unclear`: unreadable dates, a stated age that disagrees with the date of
  birth, a missing time zone, odd induction records.
- Text the keyword rules flag: health or disability, legal or money circumstances, questions
  from the applicant, text that looks like instructions to an AI, another language, empty or
  very long or repetitive answers.
- Whether two similar applications that the identity rule didn't merge are really the same
  person.
- Whether a suggested area that the applicant did **not** ask for is worth raising with them.

## What it does not handle

- **Identity is strict.** Someone who changed their name, or whose name is misspelt differently
  each time, with nothing else matching, shows up twice. That is on purpose: we don't merge when
  unsure.
- **Keyword rules are simple.** The offline drafter catches only a few negation patterns ("I
  have never welded") and only flags non-English text, it doesn't read it. It can miss tags.
- **The model can still be wrong** in ways that pass the checks: a plausible but wrong tag, or a
  weak summary. The eval reports these; staff should read the original text, not just the note.
- **Free-tier limits.** Per-minute and daily token limits slow runs down and can make the model
  fall back to offline; those drafts say so in `drafted_by` and review reasons, the eval counts
  them as errors, and a rerun only redrafts them (good replies are cached).
- **No booking.** The app records decisions; it doesn't schedule inductions, email applicants,
  or check that a slot is still free.
- **One person on one computer.** The app has no login or user accounts (the staff name is typed
  in), runs on `127.0.0.1`, and isn't built for many staff editing at once.
- **Data rules come from `areas.json`.** Rules that aren't written there (opening hours by
  holiday, capacity) aren't checked.
