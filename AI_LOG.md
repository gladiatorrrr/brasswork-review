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
