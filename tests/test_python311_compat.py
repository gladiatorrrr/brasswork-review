"""Python 3.11 compatibility check that runs on any newer Python.

Python 3.12 (PEP 701) allows an f-string to reuse its own quote character inside
{...}, e.g. f"{x or "none"}". Python 3.11 rejects that with a SyntaxError. Our
local Python is newer than 3.11, so this test catches it before CI does.
"""

import io
import sys
import tokenize
from pathlib import Path

import pytest

# Before 3.12, tokenize returns a whole f-string as one token, so this check can't
# look inside it. It isn't needed there: on 3.11 the import itself fails on such code.
pytestmark = pytest.mark.skipif(sys.version_info < (3, 12), reason="on 3.11 the interpreter itself checks this")

REPO = Path(__file__).resolve().parent.parent
PY_FILES = sorted(p for folder in ("brasswork", "tests") for p in (REPO / folder).rglob("*.py"))


def quote_of(token_text):
    """The quote characters of a string token: ' or " or ''' or \"\"\"."""
    body = token_text.lstrip("rRbBuUfF")
    return body[:3] if body[:3] in ('"""', "'''") else body[:1]


def clashes(inner_text, outer):
    """True if a string token inside an f-string's {...} would end that f-string in 3.11.

    Python 3.11 reads a whole f-string as one token, so the outer delimiter may not
    appear ANYWHERE inside {...}, not even in the text of another string there.
    """
    return outer in inner_text


def reused_quotes(source):
    """(line, text) for each string inside an f-string field that would end the f-string in 3.11."""
    problems = []
    open_quotes = []  # quotes of the f-strings we are currently inside
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        kind = tokenize.tok_name[token.type]
        if kind in ("STRING", "FSTRING_START") and open_quotes:
            if any(clashes(token.string, outer) for outer in open_quotes):
                problems.append((token.start[0], token.line.strip()[:100]))
        if kind == "FSTRING_START":
            open_quotes.append(quote_of(token.string))
        elif kind == "FSTRING_END":
            open_quotes.pop()
    return problems


def test_checker_finds_a_reused_quote():
    assert reused_quotes('x = f"{a or "b"}"\n')
    assert not reused_quotes("x = f\"{a or 'b'}\"\n")
    assert not reused_quotes('x = f"""{a or "b"}"""\n')  # legal in 3.11
    assert reused_quotes("x = f\"{a or '<b class=\"c\">'}\"\n")  # a " inside the inner string's text


@pytest.mark.parametrize("path", PY_FILES, ids=lambda p: str(p.relative_to(REPO)))
def test_no_fstring_reuses_its_quote(path):
    assert reused_quotes(path.read_text(encoding="utf-8")) == []
