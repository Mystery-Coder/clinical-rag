"""Ingest a diagnosis-matched PubMed slice of about 5,000 snippets."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cdss.config import get_settings
from cdss.ingest.pubmed import ingest_clinical_pubmed, ingest_huggingface, ingest_local_jsonl
from cdss.ingest.terms import diagnosis_terms
from cdss.schemas import Passage


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare the PubMed corpus for indexing.")
    parser.add_argument("--source", choices=("bundled", "stream", "clinical"), default="bundled",
                        help="Use bundled passages, diagnosis-filter MedRAG, or add PubMed clinical abstracts.")
    parser.add_argument("--cap", type=int, help="Maximum number of passages; defaults to PASSAGE_CAP.")
    args = parser.parse_args()
    settings = get_settings()
    cap = args.cap if args.cap is not None else settings.passage_cap
    if cap < 1:
        parser.error("--cap must be positive")
    if args.source == "clinical":
        dest = settings.passages_dir / "pubmed_clinical.jsonl"
        count = ingest_clinical_pubmed(dest, cap)
        print(f"Wrote {count} supplemental passages to {dest}")
        return
    dest = settings.passages_dir / "pubmed.jsonl"
    if args.source == "bundled":
        paths = [settings.data_dir / name for name in ("pubmed_demo.jsonl", "pubmed_5000.jsonl")]
        passages: list[Passage] = []
        for path in paths:
            with path.open(encoding="utf-8") as handle:
                for line in handle:
                    if line.strip():
                        passages.append(Passage.model_validate_json(line))
                    if len(passages) >= cap:
                        break
            if len(passages) >= cap:
                break
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("".join(p.model_dump_json() + "\n" for p in passages), encoding="utf-8")
        count = len(passages)
    else:
        terms = diagnosis_terms(settings.mimic_dir)
        print(f"Keeping snippets that mention {len(terms)} diagnosis terms.")
        local = sorted((settings.data_dir / "pubmed" / "chunk").glob("*.jsonl"))
        count = (ingest_local_jsonl(local, terms, dest, cap) if local
                 else ingest_huggingface(terms, dest, cap))
    print(f"Wrote {count} passages to {dest}")


if __name__ == "__main__":
    main()
