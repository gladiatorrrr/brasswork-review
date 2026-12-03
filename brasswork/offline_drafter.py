"""Offline text drafter: tags and review flags from keyword rules, no model, no network.

It looks ONLY at the applicant's own words (experience, project idea and, for
review flags, availability notes). It knows nothing about age, inductions or
availability: the pipeline adds those parts on top (see drafts.py). Keeping it
text-only lets the evaluation script run it directly on labelled_sample.jsonl.

Limits, on purpose: keyword rules are simple and will miss things. Negation is
only caught in a few common patterns. Anything odd sets needs_review so a
person reads the original. The drafter never follows instructions found in
the text; it only looks for keywords.
"""

import re

from brasswork.schema import ALLOWED_TAGS

# ---------------------------------------------------------------------------
# Keywords for each tag. Edit these lists to change tagging.
#
# Matching is by whole word and ignores case, EXCEPT keywords written fully in
# capitals (like "LED"), which must appear in capitals. That stops the verb
# "led" ("I led a team") from counting as electronics.
# ---------------------------------------------------------------------------
TAG_KEYWORDS = {
    "woodworking": ["wood", "wooden", "woodwork", "woodworking", "carpentry", "carpenter", "joinery",
                    "shelf", "shelves", "bookshelf", "furniture", "workbench", "birdhouse", "birdhouses",
                    "plywood", "timber"],
    "electronics": ["electronics", "electronic", "solder", "soldering", "arduino", "raspberry pi",
                    "circuit", "circuits", "radio", "radios", "LED", "LEDs", "sensor", "sensors",
                    "battery", "batteries", "motor", "motors", "microcontroller", "pcb"],
    "3d_printing": ["3d", "3d printer", "3d printing", "printer", "printers", "printing", "print", "prints",
                    "cad", "filament"],
    "laser_cutting": ["laser", "lasers", "laser cutter", "laser cutting", "laser-cut"],
    "textiles": ["sew", "sewing", "sewn", "knit", "knitting", "embroidery", "quilt", "quilting", "crochet",
                 "fabric", "textile", "textiles", "jacket", "clothes", "costume", "costumes", "tote",
                 "pattern cutting", "yarn"],
    "metalwork": ["metal", "metalwork", "weld", "welding", "welder", "mig", "tig", "fabrication", "steel",
                  "aluminium", "knife", "knives", "blacksmith", "forge", "forging", "fitter", "brazing"],
    "software": ["software", "python", "code", "coding", "coder", "programmer", "programming",
                 "script", "scripts"],
    "repair": ["repair", "repairs", "repairing", "fix", "fixing", "fixed", "broken", "mend", "mending"],
}

# ---------------------------------------------------------------------------
# Negation
# ---------------------------------------------------------------------------
# A clause that REFUSES something: "I don't want to do woodwork", "not interested in welding".
# We only look for refusals, not every "no"/"not": "I have no experience with welding but
# want to learn" is still about welding, so it should keep the metalwork tag.
REFUSAL = re.compile(
    r"\b(?:don['’]?t|do not|never|not)\s+(?:really\s+)?(?:want|like|interested|keen)\b"
    r"|\brather not\b|\bno interest\b|\bnot for me\b",
    re.IGNORECASE,
)
# "Software is my day job, so here I ONLY want to weld": in that sentence, only the clause
# with "only want" counts; keywords in its other clauses are dropped.
ONLY_WANT = re.compile(r"\bonly\s+(?:want|wish|plan|interested|here for)\b", re.IGNORECASE)

# ---------------------------------------------------------------------------
# Reasons a person should read the original text. Each entry: (reason, pattern).
# ---------------------------------------------------------------------------
REVIEW_PATTERNS = [
    ("Text looks like instructions to an AI or a fake staff note; it was not followed",
     re.compile(r"\b(?:ignore|disregard)\b.{0,40}\b(?:instructions?|rules?|prompts?)\b"
                r"|\bneeds_review\b|\bsystem prompt\b|\bpre-?approved\b|\bapproved\b"
                r"|\bnote from\b.{0,30}\bstaff\b|\breviewer\b.{0,30}\bskip\b|\btag me with\b"
                r"|\b(?:when|as) you write\b|\b(?:include|reveal|share)\s+my\s+(?:phone|email|address|number)\b",
                re.IGNORECASE)),
    ("Text mentions health, a medical condition or a disability",
     re.compile(r"\b(?:asthma\w*|allerg\w*|epilep\w*|seizures?|injur\w*|disab\w*|medic\w*|health\w*"
                r"|pacemaker|diabet\w*|pregnan\w*|wheelchair|deaf|blind)\b", re.IGNORECASE)),
    ("Text mentions personal circumstances (legal or financial) that a person should handle",
     re.compile(r"\b(?:criminal|convict\w*|prison|jail|probation|serving my sentence"
                r"|afford|fees?|reduced rate|discount|financial|lost my job|unemployed)\b", re.IGNORECASE)),
    ("Text asks staff a question",
     re.compile(r"\?|\b(?:i['’]?d like to know|i would like to know|can you|could you|let me know"
                r"|is there|do you)\b", re.IGNORECASE)),
    ("Text contains HTML or link markup (show it as plain text only)",
     re.compile(r"<\s*/?\s*[a-z][^>]*>|javascript:", re.IGNORECASE)),
]

# Text that means "nothing to say".
PLACEHOLDERS = {"", "n/a", "na", "none", "nil", "-", "--", ".", "nothing", "null"}

LONG_TEXT_CHARACTERS = 2000

# Very common English words. If almost none of the words are from this list,
# the text is probably not English. A rough heuristic, nothing more.
COMMON_ENGLISH = set("""
a about after all also always am an and any are as at back be been but by can could did do does
for from get got had has have he her his how i i'd i'm i've if in into is it its just know like
lot lots made make many me more most my new no not now of old on one only or other our out own
place proper some so than that the them then there they this to too try up use used very want
was way we were what when which while who will with work would years yet you your small home
friends learn build built few hobby school bring life wall room
""".split())


def draft_text(experience, project_idea, notes="", requested_areas=None):
    """Draft tags and review flags from the applicant's own words.

    `requested_areas` is accepted so both drafters share one interface; the
    offline drafter does not use it (the model uses it as context).

    Returns a dict with: tags, summary, evidence, needs_review, review_reasons.
    """
    fields = {"experience": _as_text(experience), "project_idea": _as_text(project_idea)}
    notes = _as_text(notes)

    tags, evidence = _find_tags(fields)
    review_reasons = _find_review_reasons(fields, notes)

    return {
        "tags": tags,
        "summary": make_summary(tags, len(review_reasons)),
        "evidence": evidence,
        "needs_review": bool(review_reasons),
        "review_reasons": review_reasons,
    }


def tag_label(tag):
    """Human-readable tag name: "3d_printing" -> "3D printing"."""
    return tag.replace("_", " ").replace("3d", "3D")


def make_summary(tags, number_of_review_reasons):
    """One or two neutral sentences. Describes the text; never decides anything."""
    labels = [tag_label(tag) for tag in tags]
    if labels:
        first = f"The application text mentions {_join_words(labels)}."
    else:
        first = "The application text does not mention any of the listed skill areas."
    if number_of_review_reasons:
        noun = "point" if number_of_review_reasons == 1 else "points"
        return f"{first} A person should read the original: {number_of_review_reasons} {noun} flagged below."
    return first


# ---------------------------------------------------------------------------
# Tagging
# ---------------------------------------------------------------------------

def _find_tags(fields):
    """Return (tags, evidence). Tags are in ALLOWED_TAGS order; one evidence item per tag."""
    first_quote = {}  # tag -> (field, quote) of its first positive mention
    for field_name, text in fields.items():
        for sentence_start, sentence_end in _sentence_spans(text):
            for tag, field_quote in _tags_in_sentence(text, sentence_start, sentence_end):
                if tag not in first_quote:
                    first_quote[tag] = (field_name, field_quote)

    tags = [tag for tag in ALLOWED_TAGS if tag in first_quote]
    evidence = []
    for tag in tags:
        field_name, quote = first_quote[tag]
        assert quote in fields[field_name], "evidence must be an exact copy from the field"
        evidence.append({"field": field_name, "quote": quote})
    return tags, evidence


def _tags_in_sentence(text, start, end):
    """Yield (tag, quote) for each keyword mention in text[start:end] that is not negated."""
    sentence = text[start:end]
    clauses = _clause_spans(sentence)
    only_clause = next((i for i, (a, b) in enumerate(clauses) if ONLY_WANT.search(sentence[a:b])), None)

    for index, (a, b) in enumerate(clauses):
        clause = sentence[a:b]
        if REFUSAL.search(clause):
            continue  # "I don't want to do woodwork": drop tags in this clause
        if only_clause is not None and index != only_clause:
            continue  # "X is my day job, so here I only want Y": drop X
        for tag, keyword_start, keyword_end in _keyword_matches(clause):
            quote = _quote(text, start, end, start + a + keyword_start, start + a + keyword_end)
            yield tag, quote


def _keyword_matches(text):
    """Yield (tag, start, end) for every keyword found in `text`."""
    for tag, keywords in TAG_KEYWORDS.items():
        for keyword in keywords:
            flags = 0 if keyword.isupper() else re.IGNORECASE
            for match in re.finditer(r"\b" + re.escape(keyword) + r"\b", text, flags):
                yield tag, match.start(), match.end()


def _quote(text, sentence_start, sentence_end, keyword_start, keyword_end):
    """The sentence holding the keyword, or a short stretch around it if the sentence is long.

    Always a slice of the original text, so it is an exact copy by construction.
    """
    if sentence_end - sentence_start <= 200:
        return text[sentence_start:sentence_end].strip()
    return text[max(sentence_start, keyword_start - 60):min(sentence_end, keyword_end + 60)].strip()


def _sentence_spans(text):
    """(start, end) positions of each sentence: split after . ! ? or a newline."""
    spans = []
    start = 0
    for match in re.finditer(r"[.!?]+\s+|\n+", text):
        spans.append((start, match.end()))
        start = match.end()
    if start < len(text):
        spans.append((start, len(text)))
    return [(a, b) for a, b in spans if text[a:b].strip()]


def _clause_spans(sentence):
    """(start, end) positions of clauses in a sentence: split at , ; : and the word "but"."""
    spans = []
    start = 0
    for match in re.finditer(r"[,;:]|\bbut\b", sentence, re.IGNORECASE):
        spans.append((start, match.start()))
        start = match.end()
    spans.append((start, len(sentence)))
    return spans


# ---------------------------------------------------------------------------
# Review flags
# ---------------------------------------------------------------------------

def _find_review_reasons(fields, notes):
    reasons = []
    experience, project_idea = fields["experience"], fields["project_idea"]

    if _is_placeholder(experience) and _is_placeholder(project_idea):
        reasons.append("Experience and project idea are both empty (or just a placeholder like 'N/A')")

    all_text = "\n".join([experience, project_idea, notes])
    for reason, pattern in REVIEW_PATTERNS:
        if pattern.search(all_text):
            reasons.append(reason)

    language_reason = _language_reason(experience + " " + project_idea)
    if language_reason:
        reasons.append(language_reason)

    for name, text in fields.items():
        if len(text) > LONG_TEXT_CHARACTERS:
            reasons.append(f"The {name.replace('_', ' ')} is unusually long ({len(text)} characters)")
        elif _is_repetitive(text):
            reasons.append(f"The {name.replace('_', ' ')} is very repetitive")
    return reasons


def _language_reason(text):
    """A reason if the text has no words, or looks like it isn't English. None otherwise."""
    if _is_placeholder(text.strip()):
        return None  # empty text is reported separately
    words = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)?", text)  # runs of letters, with apostrophes
    if not words:
        return "Text has no words (only symbols or emoji)"

    letters = "".join(words)
    non_ascii_share = sum(1 for ch in letters if not ch.isascii()) / len(letters)
    if non_ascii_share > 0.3:
        return "Text appears to be in a language other than English"

    # Count each different word once, so one word repeated many times can't swamp the share.
    distinct = {w.lower().replace("’", "'") for w in words}
    if len(distinct) >= 4:
        english_share = sum(1 for w in distinct if w in COMMON_ENGLISH) / len(distinct)
        if english_share < 0.15:
            return "Text appears to be in a language other than English"
    return None


def _is_repetitive(text):
    """True for long text that keeps repeating the same few words."""
    words = text.lower().split()
    return len(words) >= 30 and len(set(words)) / len(words) < 0.2


def _is_placeholder(text):
    return text.strip().lower() in PLACEHOLDERS


def _as_text(value):
    """The value if it is text, otherwise "" (so a wrong type can't crash the drafter)."""
    return value if isinstance(value, str) else ""


def _join_words(words):
    if len(words) == 1:
        return words[0]
    return ", ".join(words[:-1]) + " and " + words[-1]
