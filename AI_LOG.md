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
- **What changed:** the loader will iterate over lines the way Python's file iterator does
  (no phantom last line). It will still skip genuinely blank lines, because another dataset might have them.
