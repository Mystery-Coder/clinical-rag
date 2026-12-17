"""End-to-end consult: chart, retrieval, draft, NLI flags, interaction note."""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import ExitStack
from functools import lru_cache
from threading import Lock
from typing import TYPE_CHECKING

from cdss.config import FLAG, Settings, get_settings
from cdss.generate.llm import create_client, draft_steps, extractive_draft
from cdss.graph.query import GraphClient, query_terms
from cdss.guardrail.claims import recommendation_from_claims, split_claims, verify_claims
from cdss.guardrail.nli import NLI
from cdss.index.relevance import diagnosis_search_text, normalize_search_text, relevant_passages
from cdss.index.store import FaissStore
from cdss.patient.mimic import build_card
from cdss.schemas import MAX_TOP_K, Claim, ConsultResponse, Passage, PatientCard, Source
from cdss.textutil import citation_token

if TYPE_CHECKING:
    from openai import OpenAI

logger = logging.getLogger("uvicorn.error")


@lru_cache(maxsize=1)
def _encoder():
    from cdss.index.embed import MedCPT

    return MedCPT()


@lru_cache(maxsize=1)
def _verifier():
    return NLI()


def warm_models() -> None:
    _encoder().encode_query("Evidence for a clinical question")
    _verifier().label("The study reported its results.", "The study reported results.")


class MissingIndex(FileNotFoundError):
    pass


class MissingPatient(KeyError):
    pass


class ConsultResources:
    """Share read-only retrieval and client pools across consults."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = Lock()
        self._cleanup = ExitStack()
        self._store = None
        self._graph = None
        self._llm = None

    def __enter__(self) -> ConsultResources:
        return self

    def __exit__(self, *exc) -> None:
        self._cleanup.close()

    def warm(self) -> None:
        initializers: list[tuple[str, Callable[[], object]]] = [
            ("FAISS", self.store),
            ("PrimeKG/Neo4j", lambda: self.graph().initialize_driver()),
        ]
        if self.settings.llm_api_key:
            initializers.append(("LLM client", self.llm))

        for name, initialize in initializers:
            try:
                initialize()
            except Exception as exc:
                logger.warning("%s initialization failed (%s); will retry when needed.", name, type(exc).__name__)

    def store(self) -> FaissStore:
        with self._lock:
            if self._store is None:
                self._store = FaissStore(self.settings.index_dir)
                logger.info("FAISS index and passage metadata loaded (%s passages).", self._store.index.ntotal)
            return self._store

    def graph(self) -> GraphClient:
        with self._lock:
            if self._graph is None:
                settings = self.settings
                self._graph = GraphClient(
                    settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password, settings.primekg_dir,
                )
                self._cleanup.callback(self._graph.close)
                logger.info("PrimeKG lookup initialized.")
            return self._graph

    def llm(self) -> OpenAI:
        with self._lock:
            if self._llm is None:
                self._llm = create_client(self.settings.llm_base_url, self.settings.llm_api_key)
                self._cleanup.callback(self._llm.close)
                logger.info("LLM client initialized.")
            return self._llm


def _patient_lines(card: PatientCard) -> list[str]:
    return [
        f"Age {card.age}, sex {card.sex}, admission {card.admission_type}, hadm_id {card.hadm_id}.",
        "Diagnoses: " + "; ".join(card.diagnoses),
        "Prescribed drugs: " + "; ".join(card.drugs),
        "Abnormal labs: " + "; ".join(card.abnormal_labs),
    ]


def _sources(passages: list[Passage]) -> list[Source]:
    sources: list[Source] = []
    seen: set[str] = set()
    for passage in passages:
        token = citation_token(passage.id, passage.source, passage.pmid)
        if token in seen:
            continue
        seen.add(token)
        sources.append(Source(id=token, title=passage.title, url=passage.url))
    return sources


def consult(
    question: str | None = None,
    subject_id: str | None = None,
    k: int | None = None,
    settings: Settings | None = None,
) -> ConsultResponse:
    with ConsultResources(settings or get_settings()) as resources:
        return consult_with_resources(resources, question, subject_id, k)


def consult_with_resources(
    resources: ConsultResources,
    question: str | None = None,
    subject_id: str | None = None,
    k: int | None = None,
) -> ConsultResponse:
    settings = resources.settings
    k = settings.top_k if k is None else k
    if not 1 <= k <= MAX_TOP_K:
        raise ValueError(f"k must be between 1 and {MAX_TOP_K}.")
    if not question and not subject_id:
        raise ValueError("Provide a question or a MIMIC demo subject_id.")

    patient: PatientCard | None = None
    if subject_id:
        try:
            patient = build_card(settings.mimic_dir, subject_id.strip())
        except KeyError as exc:
            raise MissingPatient(str(exc)) from exc
        except FileNotFoundError as exc:
            raise MissingPatient(str(exc)) from exc

    query = (question or "").strip()
    if not query and not (patient and patient.diagnoses):
        raise ValueError("The patient card has no diagnoses and no question was given.")

    try:
        store = resources.store()
    except FileNotFoundError as exc:
        raise MissingIndex(str(exc)) from exc

    encoder = _encoder()
    if query:
        hits = store.search(encoder.encode_query(normalize_search_text(query)), MAX_TOP_K)
        passages = relevant_passages(query, [passage for passage, _score in hits])[:k]
    else:
        by_id: dict[str, Passage] = {}
        for diagnosis in patient.diagnoses[:3]:
            focus = diagnosis_search_text(diagnosis)
            if not focus:
                continue
            hits = store.search(encoder.encode_query(focus), MAX_TOP_K)
            for passage in relevant_passages(focus, [passage for passage, _score in hits]):
                by_id.setdefault(passage.id, passage)
                if len(by_id) >= k:
                    break
            if len(by_id) >= k:
                break
        passages = list(by_id.values())

    disease_terms = list(patient.diagnoses) if patient else [query, *query_terms(query)]
    drug_terms = list(patient.drugs) if patient else []
    graph_result = resources.graph().subgraph(disease_terms, drug_terms)
    if patient is not None:
        patient = patient.model_copy(update={"unmatched_drugs": graph_result.unmatched_drugs})

    if not passages:
        claims, sources = [], []
        evidence_status = "no_relevant_evidence"
        recommendation = "No relevant evidence found in the indexed literature for this consult."
    elif settings.llm_api_key:
        claims, sources, recommendation, evidence_status = _llm_recommendation(
            (question or "").strip() or "What next steps are supported for this admission?",
            passages, graph_result.lines, _patient_lines(patient) if patient else [], resources,
        )
    else:
        evidence_status = "excerpts"
        rows = split_claims(extractive_draft(passages), "", "", "")
        try:
            claims = verify_claims(rows, passages, _verifier()) if rows else []
        except Exception:
            claims = [Claim(text=text, citation_ids=cites, support="unsupported", flag=FLAG) for text, cites in rows]
        sources = _sources(passages)
        recommendation = recommendation_from_claims(claims) or "No retrieved evidence excerpts were available."

    return ConsultResponse(
        mode="llm" if settings.llm_api_key else "extractive",
        evidence_status=evidence_status,
        recommendation=recommendation,
        claims=claims,
        interactions=graph_result.interactions,
        general_contraindications=graph_result.general_contraindications,
        medication_check=graph_result.medication_check,
        sources=sources,
        patient=patient,
        graph_context=graph_result.lines,
    )


def _llm_recommendation(
    question: str, passages: list[Passage], graph_lines: list[str], patient_lines: list[str],
    resources: ConsultResources,
):
    settings = resources.settings
    sources = [
        Source(id=f"E{i}", title=f"{p.title} ({citation_token(p.id, p.source, p.pmid)})", url=p.url, excerpt=p.content)
        for i, p in enumerate(passages, 1)
    ]
    try:
        draft = draft_steps(
            question, passages, graph_lines, patient_lines,
            settings.llm_base_url, settings.llm_api_key, settings.llm_model, client=resources.llm(),
        )
    except Exception:
        return [], sources, "The language model could not produce suggestions. Review the retrieved sources or retry.", "provider_error"

    claims: list[Claim] = []
    try:
        nli = _verifier() if draft.steps else None
    except Exception:
        nli = None
    for step in draft.steps:
        text = " ".join(step.text.split())
        if not text:
            continue
        valid = step.passage <= len(passages)
        citation = [f"E{step.passage}"] if valid else []
        supported = valid and nli is not None and verify_claims(
            [(text, [])], [passages[step.passage - 1]], nli,
        )[0].support == "supported"
        claims.append(Claim(text=text, citation_ids=citation, support="supported" if supported else "unsupported",
                            flag=None if supported else FLAG))
    steps = [claim for claim in claims if claim.support == "supported"]
    recommendation = "\n".join(
        f"{i}. {claim.text} [{claim.citation_ids[0]}]" for i, claim in enumerate(steps, 1)
    ) or "Literature was retrieved, but it did not support suggested next steps for this question."
    return claims, sources, recommendation, ("supported" if steps else "unsupported")
