"""Conservative lexical relevance gate after dense retrieval for typed questions."""

import re
from html import unescape

from cdss.schemas import Passage

_STOP = set("""
about according across address affect analysis and answer approach assess assessing available because
best can case clinical clinician clinicians consider consideration considerations could determine did does during evaluate
evaluating evaluation evidence explain for found from give have help how informs information literature manage
management measure measured measures might need next option options outcome outcomes patient patients
people perform provide recommendation recommend report reported response result results review say should
show steps studies study systematic tell than that the their them there these this those treatment using what
when where which while will with would work works
""".split())

_ESSENTIAL_HYPERTENSION = re.compile(
    r"\b(?:unspecified\s+)?(?:essential(?:\s+\(primary\))?|primary(?:\s+arterial)?)\s+hypertension\b",
    re.IGNORECASE,
)
_CODING_PREFIX = re.compile(r"^(?:other(?: specified| and unspecified)?|unspecified)\s+", re.IGNORECASE)
_CODING_CLAUSE = re.compile(
    r",\s*(?:unspecified(?: organism)?|organism unspecified|site not specified|not elsewhere classified)"
    r"(?=\s*(?:,|$))",
    re.IGNORECASE,
)
_DIAGNOSIS_ALIASES = {
    "accidental puncture and laceration of a circulatory system organ or structure during a circulatory system procedure":
        "iatrogenic vascular injury from a procedure",
    "acute embolism and thrombosis of left iliac vein": "acute left iliac vein thrombosis",
}


def normalize_search_text(text: str) -> str:
    for label, term in _DIAGNOSIS_ALIASES.items():
        text = re.sub(rf"\b{re.escape(label)}\b", term, text, flags=re.IGNORECASE)
    return _ESSENTIAL_HYPERTENSION.sub("essential hypertension", text)


def diagnosis_search_text(diagnosis: str) -> str:
    """Remove standalone coding qualifiers while keeping clinical details."""
    text = normalize_search_text(diagnosis.strip())
    text = _CODING_PREFIX.sub("", text)
    return _CODING_CLAUSE.sub("", text).strip()


def _terms(text: str) -> set[str]:
    normalized = re.sub(r"\bportal pulmonary\b", "portopulmonary", unescape(text.lower()))
    normalized = normalize_search_text(normalized)
    normalized = re.sub(r"\binjuries\b", "injury", normalized)
    tokens = re.findall(r"[a-z][a-z0-9]+", normalized)
    return {token.rstrip("s") if len(token) > 4 else token for token in tokens
            if token not in _STOP and len(token) > 2}


def relevant_passages(question: str, passages: list[Passage]) -> list[Passage]:
    terms = _terms(question)
    if not terms:
        return []
    selected = []
    for passage in passages:
        title = _terms(passage.title)
        content = _terms(passage.content)
        if len(terms & title) >= min(2, len(terms)) and len(terms & (title | content)) / len(terms) >= 0.8:
            selected.append(passage)
    return selected
