"""Small helpers for cleaning text typed in by people."""

import unicodedata


def strip_invisible(text):
    """Remove invisible "format" characters such as zero-width spaces.

    Unicode puts characters like U+200B (zero-width space), U+200D (zero-width
    joiner), U+FEFF (byte order mark) and U+00AD (soft hyphen) in the category
    "Cf". They don't show on screen, so "abc​@x.com" looks exactly like
    "abc@x.com" but is a different string. We drop every Cf character.
    """
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def clean_text(value):
    """Return `value` as a trimmed string with invisible characters removed.

    Anything that is not text (None, a list, a dict, ...) becomes "".
    A whole number (for example a phone typed without quotes) becomes its digits.
    """
    if isinstance(value, bool):  # bool is a subclass of int in Python; reject it first
        return ""
    if isinstance(value, int):
        value = str(value)
    if not isinstance(value, str):
        return ""
    return strip_invisible(value).strip()
