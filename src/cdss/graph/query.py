"""Two-hop PrimeKG lookup. Name misses are recorded and not guessed."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING

from cdss.schemas import Interaction, MedicationCheck
from cdss.textutil import norm_name

if TYPE_CHECKING:
    from neo4j import Driver

logger = logging.getLogger("uvicorn.error")

_WORD = re.compile(r"[a-z0-9][a-z0-9+/\-]{3,}")
_GENERIC_DISEASES = {
    "injury",
    "disease",
    "syndrome",
    "disorder",
    "failure",
    "infection",
    "cancer",
    "tumor",
    "tumour",
    "fever",
    "shock",
    "pain",
}


def _names(path: Path) -> dict[str, list[str]]:
    file = path / "names.json"
    if not file.exists():
        return {"Disease": [], "Drug": []}
    return json.loads(file.read_text(encoding="utf-8"))


def _covered_by_longer(name: str, longer_names: list[str]) -> bool:
    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", longer)
        for longer in longer_names
    )


@lru_cache(maxsize=12000)
def _term_pattern(name: str) -> re.Pattern:
    return re.compile(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])")


def match_diseases(titles: list[str], disease_names: list[str], limit: int = 20) -> list[str]:
    ordered = sorted(disease_names, key=len, reverse=True)
    hits: list[str] = []
    for title in titles:
        text = norm_name(title)
        if not text:
            continue
        if text in disease_names and text not in hits and text not in _GENERIC_DISEASES:
            hits.append(text)
        for name in ordered:
            if len(name) < 5 or name in _GENERIC_DISEASES:
                continue
            if _term_pattern(name).search(text) and name not in hits:
                hits.append(name)
            if len(hits) >= limit:
                break
        if len(hits) >= limit:
            break
    kept: list[str] = []
    for name in sorted(hits, key=len, reverse=True):
        if _covered_by_longer(name, kept):
            continue
        kept.append(name)
    return kept[:limit]


def match_drugs(drugs: list[str], drug_names: list[str]) -> tuple[list[str], list[str]]:
    exact = set(drug_names)
    ordered = sorted((name for name in drug_names if len(name) >= 4), key=len, reverse=True)
    matched: list[str] = []
    missed: list[str] = []
    for drug in drugs:
        text = norm_name(drug)
        found = None
        if text in exact:
            found = text
        else:
            for name in ordered:
                if _term_pattern(name).search(text):
                    found = name
                    break
        if found and found not in matched:
            matched.append(found)
        elif found is None:
            missed.append(drug)
    return matched, missed


def query_terms(question: str) -> list[str]:
    return list(dict.fromkeys(_WORD.findall(norm_name(question))))


class GraphClient:
    def __init__(self, uri: str, user: str, password: str, primekg_dir: Path) -> None:
        self.uri = uri
        self.user = user
        self.password = password
        self.primekg_dir = primekg_dir
        self._names = _names(primekg_dir)
        self._driver = None
        self._driver_lock = Lock()

    def initialize_driver(self) -> None:
        if self.password:
            self._get_driver()

    def _get_driver(self) -> Driver:
        from neo4j import GraphDatabase

        with self._driver_lock:
            if self._driver is None:
                self._driver = GraphDatabase.driver(
                    self.uri, auth=(self.user, self.password), connection_timeout=3,
                )
                logger.info("Neo4j driver initialized.")
            return self._driver

    def close(self) -> None:
        with self._driver_lock:
            if self._driver is not None:
                self._driver.close()
                self._driver = None

    def subgraph(self, disease_terms: list[str], drug_terms: list[str]) -> GraphResult:
        diseases = match_diseases(disease_terms, self._names.get("Disease", []))
        drugs, missed = match_drugs(drug_terms, self._names.get("Drug", []))
        no_meds = MedicationCheck(notes=["No chart medications were supplied."])
        if not diseases and not drugs:
            check = MedicationCheck(status="incomplete", notes=["No chart medications matched PrimeKG."]) if drug_terms else no_meds
            return GraphResult([], [], [], missed, check)
        if not self.password:
            check = MedicationCheck(status="unavailable", notes=["Neo4j is unavailable."]) if drug_terms else no_meds
            return GraphResult([], [], [], missed, check)
        from neo4j.exceptions import DriverError, Neo4jError

        lines: list[str] = []
        interactions: list[Interaction] = []
        general: list[Interaction] = []
        notes = []
        if missed:
            notes.append(f"{len(missed)} chart medication name(s) did not match PrimeKG.")
        if drug_terms and not diseases:
            notes.append("No chart diagnoses matched PrimeKG for contraindication lookup.")
        elif drug_terms:
            uncovered = sum(
                not any(_term_pattern(name).search(norm_name(term)) for name in diseases)
                for term in disease_terms
            )
            if uncovered:
                notes.append(f"{uncovered} chart diagnosis name(s) were not matched for contraindication lookup.")
        try:
            with self._get_driver().session() as session:
                if drug_terms:
                    counts = {kind: session.run(
                        f"MATCH ()-[:{kind}]->() RETURN count(*) AS n"
                    ).single()["n"] for kind in ("DRUG_DRUG", "CONTRAINDICATION")}
                    summary_path = self.primekg_dir / "summary.json"
                    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
                    expected = summary.get("relationship_counts", {})
                    if any(count < expected.get(kind, 1) for kind, count in counts.items()):
                        notes.append("Neo4j is missing medication relationships from the PrimeKG slice.")
                symptoms = session.run(
                    """MATCH (d:Disease)-[:HAS_SYMPTOM]->(ph:Phenotype)
                       WHERE d.name_norm IN $diseases RETURN d.name AS disease, ph.name AS symptom LIMIT 30""",
                    diseases=diseases,
                )
                for row in symptoms:
                    lines.append(f"{row['disease']} -[:HAS_SYMPTOM]-> {row['symptom']}")
                rows = session.run(
                    """
                    UNWIND $diseases AS name
                    MATCH (d:Disease {name_norm: name})
                    MATCH (drug:Drug)-[rel:INDICATION|CONTRAINDICATION]->(d)
                    RETURN DISTINCT d.name AS disease, drug.name AS drug, drug.name_norm IN $drugs AS chart_drug,
                           type(rel) AS rel_type, rel.display_relation AS rel_label
                    ORDER BY chart_drug DESC, rel_type, disease, drug
                    LIMIT 81
                    """,
                    diseases=diseases,
                    drugs=drugs,
                )
                disease_rows = list(rows)
                if len(disease_rows) > 80 and disease_rows[80]["chart_drug"]:
                    notes.append("Some chart-related disease findings exceeded the display limit.")
                for row in disease_rows[:80]:
                    if row["drug"] and row["rel_type"]:
                        label = row["rel_label"] or row["rel_type"]
                        via = f"{row['drug']} -[:{row['rel_type']}]-> {row['disease']}"
                        lines.append(via)
                        if row["rel_type"] == "CONTRAINDICATION":
                            (interactions if row["chart_drug"] else general).append(
                                Interaction(
                                    drug_a=row["drug"],
                                    drug_b=row["disease"],
                                    relation=label,
                                    via=via,
                                )
                            )
                if len(drugs) >= 2:
                    pairs = session.run(
                        """
                        UNWIND $drugs AS left
                        UNWIND $drugs AS right
                        WITH left, right WHERE left < right
                        MATCH (a:Drug {name_norm: left})-[rel:DRUG_DRUG]-(b:Drug {name_norm: right})
                        RETURN a.name AS drug_a, b.name AS drug_b, rel.display_relation AS rel_label
                        ORDER BY drug_a, drug_b
                        LIMIT 41
                        """,
                        drugs=drugs,
                    )
                    pair_rows = list(pairs)
                    if len(pair_rows) > 40:
                        notes.append("Some chart medication pairs exceeded the display limit.")
                    seen: set[tuple[str, str]] = set()
                    for row in pair_rows[:40]:
                        key = tuple(sorted((row["drug_a"], row["drug_b"])))
                        if key in seen:
                            continue
                        seen.add(key)
                        label = row["rel_label"] or "drug_drug"
                        via = f"{row['drug_a']} -[:DRUG_DRUG]-> {row['drug_b']}"
                        lines.append(via)
                        interactions.append(
                            Interaction(
                                drug_a=row["drug_a"],
                                drug_b=row["drug_b"],
                                relation=label,
                                via=via,
                            )
                        )
        except (DriverError, Neo4jError):
            check = MedicationCheck(status="unavailable", notes=["Neo4j could not complete the lookup."]) if drug_terms else no_meds
            return GraphResult([], [], [], missed, check)
        unique_lines = list(dict.fromkeys(lines))
        check = MedicationCheck(status="incomplete" if notes else "complete", notes=notes) if drug_terms else no_meds
        return GraphResult(unique_lines, interactions, general, missed, check)


@dataclass
class GraphResult:
    lines: list[str]
    interactions: list[Interaction]
    general_contraindications: list[Interaction]
    unmatched_drugs: list[str]
    medication_check: MedicationCheck
