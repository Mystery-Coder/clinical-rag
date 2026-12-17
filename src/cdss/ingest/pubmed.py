"""Stream MedRAG PubMed snippets and keep a diagnosis-matched college slice."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from xml.etree import ElementTree

from cdss.schemas import Passage
from cdss.textutil import chunk_content


def pubmed_url(pmid: str | None, snippet_id: str) -> str:
    if pmid:
        return f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
    return f"https://pubmed.ncbi.nlm.nih.gov/?term={snippet_id}"


def passages_from_row(row: dict, max_chars: int = 1800) -> list[Passage]:
    title = (row.get("title") or "").strip()
    content = (row.get("content") or "").strip()
    snippet_id = str(row.get("id") or row.get("PMID") or "")
    pmid = str(row.get("PMID") or row.get("pmid") or "").strip() or None
    pieces = chunk_content(content, max_chars=max_chars)
    passages: list[Passage] = []
    for index, piece in enumerate(pieces):
        piece_id = snippet_id if len(pieces) == 1 else f"{snippet_id}#{index}"
        passages.append(
            Passage(
                id=piece_id,
                title=title,
                content=piece,
                source="pubmed",
                pmid=pmid,
                url=pubmed_url(pmid, snippet_id),
            )
        )
    return passages


def _matches(row: dict, terms: list[str]) -> bool:
    blob = f"{row.get('title', '')} {row.get('content', '')}".lower()
    return any(term in blob for term in terms)


def _write(passages: list[Passage], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8") as handle:
        for passage in passages:
            handle.write(passage.model_dump_json() + "\n")


def ingest_local_jsonl(paths: list[Path], terms: list[str], dest: Path, cap: int) -> int:
    kept: list[Passage] = []
    for path in sorted(paths, reverse=True):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                if not _matches(row, terms):
                    continue
                kept.extend(passages_from_row(row))
                if len(kept) >= cap:
                    _write(kept[:cap], dest)
                    return cap
    _write(kept, dest)
    return len(kept)


def ingest_huggingface(terms: list[str], dest: Path, cap: int) -> int:
    from huggingface_hub import HfFileSystem

    fs = HfFileSystem()
    paths = sorted(fs.glob("datasets/MedRAG/pubmed/chunk/*.jsonl"), reverse=True)
    if not paths:
        raise FileNotFoundError("No JSONL files under datasets/MedRAG/pubmed/chunk")
    kept: list[Passage] = []
    for path in paths:
        with fs.open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                if not _matches(row, terms):
                    continue
                kept.extend(passages_from_row(row))
                if len(kept) >= cap:
                    _write(kept[:cap], dest)
                    return cap
    _write(kept, dest)
    return len(kept)


# Public PubMed records that fill gaps in the bundled historical corpus.
CLINICAL_PMIDS = (
    "26038619", "21986688",                         # Procedure-related vascular injury
    "36375763", "11099239", "26780738", "34807722",  # Venous thrombosis and pulmonary embolism
    "35378257", "38033089",                         # Heart failure and atrial fibrillation
    "31573350",                                     # Community-acquired pneumonia
    "38527522",                                     # Acute kidney injury in cirrhosis
)


def ingest_clinical_pubmed(dest: Path, cap: int) -> int:
    ids = CLINICAL_PMIDS[:cap]
    params = urlencode({"db": "pubmed", "id": ",".join(ids), "retmode": "xml"})
    with urlopen(f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?{params}", timeout=20) as response:
        root = ElementTree.parse(response).getroot()

    by_pmid: dict[str, list[Passage]] = {}
    for record in root.findall("./PubmedArticle/MedlineCitation"):
        pmid = record.findtext("PMID", "")
        article = record.find("Article")
        if pmid not in ids or article is None:
            continue
        title = article.find("ArticleTitle")
        content = "\n".join(" ".join("".join(part.itertext()).split())
                            for part in article.findall("Abstract/AbstractText"))
        if title is not None and content.strip():
            by_pmid[pmid] = passages_from_row({
                "id": f"clinical-{pmid}", "pmid": pmid,
                "title": "".join(title.itertext()), "content": content,
            })

    missing = [pmid for pmid in ids if not by_pmid.get(pmid)]
    if missing:
        raise ValueError(f"PubMed did not return usable abstracts for: {', '.join(missing)}")
    passages = [passage for pmid in ids for passage in by_pmid[pmid]][:cap]
    _write(passages, dest)
    return len(passages)
