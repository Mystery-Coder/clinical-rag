"""Conservative lexical relevance gate after dense retrieval for typed questions."""

import re
from html import unescape

from cdss.schemas import Passage

_STOP = set("""
about according across address affect analysis answer approach assess assessing available because
best can case clinical clinician clinicians consider consideration considerations could determine did does during evaluate
evaluating evaluation evidence explain found from give have help how informs information manage
management measure measures might need next option options outcome outcomes patient patients
perform provide recommendation recommend report reported response result results review should
show steps studies study systematic tell that the their them these this those treatment using what
when where which while will with would work works
""".split())


def _terms(text: str) -> set[str]:
    normalized = re.sub(r"\bportal pulmonary\b", "portopulmonary", unescape(text.lower()))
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
