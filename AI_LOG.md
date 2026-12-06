# AI log

## Tools used

| Tool | Used for |
|------|----------|
| Claude Code (Claude Opus 5.5, in VS Code) | Reading the brief and data, profiling the data for edge cases, scaffolding, writing code and tests phase by phase. I review, run and question every change before merging. |

## Where the AI was wrong, or I changed what it gave me

Entries are added as they happen, newest last.

### 1. A phantom "blank line" in applications.jsonl

- **What it said:** while profiling the data, the AI reported that `applications.jsonl` has a
  blank line at the end (line 211) that the loader should skip.
- **What was actually true:** the file has exactly 210 lines and ends with a normal newline.
  The profiling script split the text on `"\n"`, which produces an empty string after the
  last newline, and counted that as a line.
- **How it was noticed:** `wc -l` reported 210 lines, not 211. Checking the last bytes with
  `od -c` showed the file ends `...}}\n` with no second newline, and `grep -c '^$'` found 0 blank lines.
- **What changed:** the loader iterates over lines the way Python's file iterator does
  (no phantom last line). A genuinely blank line (another dataset might have one) is not
  skipped silently: it goes to `rejected.csv` with reason "blank line", because the brief
  says every line is validated.

### 2. Misleading position in the "invalid JSON" reason

- **What it wrote:** the first version of the loader passed each line to `json.loads` with
  its trailing newline still on. For the truncated line 156 the reason said
  `... (column 1)`, which pointed at the wrong place.
- **What was actually true:** the line is cut off after 350 characters. Because the newline
  was included, Python reported the error at "line 2, column 1", the empty position after
  the newline, and the code only printed the column.
- **How it was noticed:** reading `output/rejected.csv` after the first real run. "Column 1"
  made no sense for a line that clearly starts with valid JSON, so I printed the error's
  `pos` and the line's length (350 = 350).
- **What changed:** the line is stripped before parsing. The reason now says
  `at character 351 of 350 (the line ends early: it looks cut off)`, and the loader recovers
  the `application_id` from the broken text when it can, so staff can find it. Both are covered by tests.

### 3. My first identity rule for repeat applicants was too loose

- **What it proposed:** in the first summary, the AI suggested "same person = same
  normalised email AND same date of birth".
- **What was wrong with it:** it never looks at the name. Twins sharing a family email have
  the same email *and* the same date of birth, so they would have been merged, and one
  child's application would be silently hidden from staff. It also missed people who changed
  their email but kept their name and date of birth.
- **How it was noticed:** I reviewed the rule against the shared family email in the data
  (two Kulkarni children) and asked what happens when the shared-email children are twins.
- **What changed:** I replaced it with a name-anchored rule: same normalised name AND (same
  email OR same date of birth OR same phone, last 10 digits), grouped transitively. A shared
  email or phone with a different name is never merged. Tests cover the family-email and
  shared-phone cases.

### 4. My first edge-case summary missed half the traps in the free text

- **What it said:** the first summary listed the free-text traps it found: two prompt
  injections, a health mention, Hindi text, emoji-only text and an empty application.
- **What was actually true:** the profiling script only grepped for a handful of keywords I
  guessed in advance, so it could only find what I already expected. Listing every *distinct*
  sentence in `experience` and `project_idea` showed more: a prompt injection asking the AI to
  copy the applicant's phone number and emergency contact into the summary, HTML/JavaScript in
  a project idea (`<img onerror=...>`, a `javascript:` link), a criminal-record mention, a
  request for a reduced fee, `N/A` placeholders, a 50,000-character `LED LED LED...` field, a
  9,520-character repeated paragraph, and Spanish text in the applications file.
- **How it was noticed:** while building the offline drafter I printed the distinct phrases to
  choose general keyword lists, and saw texts that none of the earlier patterns matched.
- **What changed:** the drafter flags these kinds generally (instruction-like text, HTML markup,
  personal circumstances, placeholders, long or repetitive text). HTML in the data is noted for
  the review app, which must show all text escaped. Lesson: look at all distinct values, not
  only the ones a guessed pattern finds.

### 5. Language check misfired on a repeated word

- **What it wrote:** the first "is this English?" check measured the share of common English
  words among *all* words.
- **What was wrong:** the application whose project idea is `LED` repeated thousands of times was
  flagged "language other than English", because one non-dictionary word swamped the count.
- **How it was noticed:** reading the list of review reasons per application after the first run.
- **What changed:** the share is computed over *distinct* words. The spam text is still flagged,
  correctly, as unusually long; only the Hindi and Spanish applications are now flagged as non-English.

### 6. Assumed the openai library's internals from memory

- **What it assumed:** while writing tests that fake API errors (429, 400, timeouts), the AI
  planned to build them with `httpx`, which older versions of the `openai` library use.
- **What was actually true:** the pinned `openai==3.63.0` is built on a different HTTP library
  (`httpx2`); `import httpx` failed with `ModuleNotFoundError`.
- **How it was noticed:** a quick import check before writing the tests failed. I then inspected
  the installed library (`inspect.signature` on `OpenAI`, `chat.completions.create` and the error
  classes) instead of trusting memory, and confirmed the parts the code uses (`base_url`,
  `max_retries`, `timeout`, `response_format`, `extra_body`, and the exception classes) are all there.
- **What changed:** the tests build fake errors with `httpx2`, matching the installed library.
  Lesson: check the installed version's real API, especially after a major version jump.

### 7. Model failures were logged without the reason

- **What it wrote:** on a failed call, the drafter logged only the error class and try count,
  e.g. `InternalServerError after 3 tries`.
- **What was wrong:** the first real hosted-model run failed on all three applications, and the log
  couldn't say why. The `openai` library's own message was just `Error code: 503`, because
  the provider sent its error body as a JSON *list*, which the library doesn't unpack. A wrong prompt,
  wrong JSON mode or a provider outage would all have looked the same.
- **How it was noticed:** reading `llm_calls.jsonl` after the run, then making single diagnostic
  calls and printing the raw response body. It said: "This model is currently experiencing high
  demand... Please try again later" (HTTP 503), even for a trivial prompt without JSON mode.
- **What changed:** failures now record `HTTP <status>: <server message>` (read from the body,
  list or object) in the log, the console note and the draft's review reason. The fallback itself
  had worked correctly: all three applications got offline drafts flagged for review.

### 8. Output filter was stricter than asked and threw away the useful part

- **What it wrote:** the cleaning step removed any model review reason containing decision
  words ("approved", "declined", ...), the same filter as for the summary.
- **What was wrong:** on the first real model draft of the injection application, the model
  correctly explained the attack by quoting it ("...instructions to ignore rules and approve the
  application"). The filter dropped that sentence, so the draft said the model flagged it
  "without a reason". The brief for this step only asked for the filter on summary and questions:
  review reasons *describe* problems, so quoting decision words there is expected.
- **How it was noticed:** reading the three real model drafts side by side with the call log;
  the reason "Dropped 1 model review reason(s)" next to "flagged without a reason" didn't add up.
  The same reading showed a duplicated evidence quote and ".;" in an area reason.
- **What changed:** review reasons are filtered for contact details only; summary and questions
  still block decision words too. Duplicate evidence is listed once; reason punctuation is tidied.
  Because cleaning runs after the cache, the fix was checked on the cached replies with no new calls.

### 9. Every 400 error was blamed on JSON mode

- **What it wrote:** on any HTTP 400 the drafter assumed the provider didn't support
  `response_format`, switched JSON mode off for the rest of the run, and retried.
- **What was wrong:** a 400 can have other causes, e.g. an option in `LLM_EXTRA_BODY` the provider
  doesn't accept. Then JSON mode would be switched off for no reason (and a call wasted).
- **How it was noticed:** while planning the `reasoning_effort` speed test I asked what happens if
  the provider rejects `"minimal"`; tracing the code showed it would wrongly blame JSON mode.
- **What changed:** if the retry without `response_format` is also rejected, JSON mode is switched
  back on and the error is reported as a bad request. Covered by a test.

### 10. SQLite connections were never closed

- **What it wrote:** the first version of the decisions store used `with sqlite3.connect(...) as conn:`
  for every read, the common pattern in examples.
- **What was wrong:** in Python's `sqlite3`, the `with` block only commits or rolls back; it does
  **not** close the connection. Every page view would have left a connection open until garbage
  collection.
- **How it was noticed:** re-reading the store code before writing tests, and checking what
  `sqlite3.Connection.__exit__` actually does.
- **What changed:** every read goes through one `_fetch` helper with `try/finally: conn.close()`, and
  writes close their connection the same way.

### 11. Python 3.12-only f-strings slipped in, and my first two checks for them were wrong

- **What it wrote:** a mechanical clean-up changed `<span class=muted>` to `<span class="muted">`
  everywhere in the app's HTML code. Two of those spans sat inside the `{...}` of double-quoted
  f-strings.
- **What was wrong:** Python 3.12+ accepts that (PEP 701), Python 3.11 does not. Local tests ran on
  3.14 and passed; the project promises 3.11+.
- **How it was noticed:** the GitHub Actions job on Python 3.11 failed with
  `SyntaxError: f-string: unterminated string`.
- **What else went wrong while fixing it:** I wrote a local check so this is caught without CI.
  `ast.parse(feature_version=(3, 11))` turned out not to catch it at all. My first tokenizer rule
  was too strict (it flagged `f"""{d["a"]}"""`, which 3.11 allows). My second rule was too loose:
  it only compared quote characters and missed the actual bug, a `"` inside the *text* of a
  single-quoted string inside the braces. I only saw that because the second version reported zero
  problems while CI had just failed on such a line.
- **What changed:** the rule is now "the outer delimiter may not appear anywhere inside `{...}`",
  with self-tests for all three cases, run on every `.py` file (`tests/test_python311_compat.py`).
  The two lines use a named constant instead of inline markup. One more surprise: on Python 3.11
  itself, `tokenize` doesn't split f-strings into parts, so the check can't see inside them there;
  it now runs on 3.12+ only (on 3.11 the import itself is the check). CI also had `fail-fast` on,
  so the 3.14 job showed as failed when it had only been cancelled; it is now off.

### 12. The eval report overstated the model

- **What it wrote:** the first eval report computed stability over every sample, and compared the
  model's scores with offline's scores on all 30 samples.
- **What was wrong:** on an early hosted-model run the free-tier quota ran out after 12 successful
  drafts (78 of 90 fell back). No sample had two successful runs, yet the report said "Fully stable samples: 100%", a
  number with nothing behind it. And the model was scored only on 12 easy samples (none of the hard
  cases S25–S30), while offline was scored on all 30, so the headline table compared different things.
- **How it was noticed:** reading the rebuilt report next to the eval log, which showed run 2 had
  0 successful drafts. 100% stability over 3 runs was impossible.
- **What changed:** stability only counts samples with two or more successful runs and otherwise says
  "not measurable"; per-run exact match shows how many drafts each figure rests on; a new
  "Same samples only" table scores offline on exactly the samples the model was scored on (model 75.0%
  vs offline 91.7% exact match on those 12). Eval rows now also keep the evidence and summary, so a
  wrong tag can be traced to the words that caused it.

### 13. The first prompt let the model tag whatever a project might involve

- **What it wrote:** the system prompt defined tags in one line ("skills or interests ... the
  applicant has or wants to pursue").
- **What was wrong:** on Groq `qwen/qwen3.8-27b` the model added tags the staff member never chose:
  `electronics` for "I fix friends' broken gadgets" (18 false positives), `software` for CAD
  design, and `software` for "Software is my day job, so here I only want to weld". Tag exact match
  was 65.6% against 90.0% for the keyword rules, and the same 10 samples failed in all 3 runs.
- **How it was noticed:** the failing-cases and per-tag tables in `eval.md`: high recall, low
  precision, concentrated in `electronics` and `software`.
- **What changed:** prompt v2 says a tag needs a direct mention, gives a one-line meaning for
  `repair`, `electronics` and `software`, and says "here I only want X" means tag only X. The rules
  are general definitions, not fixes for single samples (S02's label counts a day job as
  `software`, so "ignore the day job" would have been wrong). Result: 86.2% exact match, micro F1
  0.941, 100% stable. New cost: "I worked in a fabrication shop" no longer gets `metalwork` (3
  misses). Both prompt versions stay in `eval.md` for comparison.
