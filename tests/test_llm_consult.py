import json
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from cdss.api import app
from cdss.config import get_settings
from cdss.graph.query import GraphClient, GraphResult
from cdss.pipeline import consult
from cdss.schemas import MedicationCheck, Passage, PatientCard


class StartupTest(unittest.TestCase):
    def test_health_is_available_after_both_models_warm_up(self):
        with patch("cdss.pipeline._encoder") as encoder, patch("cdss.pipeline._verifier") as verifier:
            with TestClient(app) as client:
                encoder.return_value.encode_query.assert_called_once()
                verifier.return_value.label.assert_called_once()
                response = client.get("/health")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {"status": "ok"})


class LLMConsultTest(unittest.TestCase):
    def mock(self, target):
        patcher = patch(target)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def setUp(self):
        self.settings = replace(get_settings(), llm_api_key="test", llm_model="test-model")
        self.text = "Consider reviewing the study eligibility criteria before applying the findings."
        self.passages = [
            Passage(id=f"trial#{i}", title="Trial report", content=text, source="pubmed",
                    pmid="123", url="https://pubmed.ncbi.nlm.nih.gov/123/")
            for i, text in enumerate([self.text, "A separate section reports follow-up results."])
        ]
        self.store = self.mock("cdss.pipeline.FaissStore")
        self.store.return_value.search.return_value = [(passage, 1.0) for passage in self.passages]
        self.mock("cdss.pipeline._encoder")
        graph = self.mock("cdss.pipeline.GraphClient")
        graph.return_value.subgraph.return_value = GraphResult([], [], [], [], MedicationCheck())
        nli = self.mock("cdss.pipeline._verifier")
        nli.return_value.label.return_value = "neutral"
        client = self.mock("openai.OpenAI")
        self.create = client.return_value.chat.completions.create

    def respond(self, raw):
        self.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=raw),
        )])

    def test_api_returns_only_supported_steps_and_checks_exact_cited_chunk(self):
        self.respond(json.dumps({"steps": [
            {"text": self.text, "passage": 1},
            {"text": self.text, "passage": 2},
            {"text": "An out-of-range citation should not be shown as evidence.", "passage": 99},
        ]}))
        with patch("cdss.pipeline.get_settings", return_value=self.settings):
            response = TestClient(app).post("/consult", json={"question": "What does the trial report?"})
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["mode"], "llm")
        self.assertEqual(result["recommendation"], f"1. {self.text} [E1]")
        self.assertEqual([c["support"] for c in result["claims"]], ["supported", "unsupported", "unsupported"])
        self.assertEqual([c["citation_ids"] for c in result["claims"]], [["E1"], ["E2"], []])
        self.assertEqual([source["id"] for source in result["sources"]], ["E1", "E2"])
        self.create.assert_called_once()

    def test_empty_draft_and_no_retrieved_evidence(self):
        self.respond('{"steps": []}')
        result = consult("Trial report", settings=self.settings)
        self.assertFalse(result.claims)
        self.assertEqual(result.evidence_status, "unsupported")
        self.assertTrue(result.sources)
        self.store.return_value.search.return_value = []
        self.create.reset_mock()
        result = consult("Trial report", settings=self.settings)
        self.assertIn("No relevant evidence found", result.recommendation)
        self.create.assert_not_called()

    def test_invalid_provider_output_and_no_key(self):
        self.respond("Not valid JSON")
        result = consult("Trial report", settings=self.settings)
        self.assertIn("could not produce suggestions", result.recommendation)
        self.create.reset_mock()
        result = consult("Trial report", settings=replace(self.settings, llm_api_key=""))
        self.assertEqual(result.mode, "extractive")
        self.assertIn(self.text.rstrip("."), result.recommendation)
        self.create.assert_not_called()

    def test_focused_question_uses_chart_for_generation_without_expanding_retrieval(self):
        self.respond('{"steps": []}')
        chart = self.mock("cdss.pipeline.build_card")
        chart.return_value = PatientCard(subject_id="demo", hadm_id="admission", diagnoses=["Unrelated diagnosis"])
        consult("Trial report", subject_id="demo", settings=self.settings)
        from cdss.pipeline import _encoder
        _encoder.return_value.encode_query.assert_called_once_with("Trial report")
        self.assertIn("Unrelated diagnosis", self.create.call_args.kwargs["messages"][1]["content"])

    def test_irrelevant_hits_do_not_call_the_provider(self):
        result = consult("How do I configure a space telescope?", settings=self.settings)
        self.assertEqual(result.evidence_status, "no_relevant_evidence")
        self.assertFalse(result.sources)
        self.create.assert_not_called()

    def test_api_rejects_invalid_k(self):
        client = TestClient(app)
        for value in (-1, 0, 21, 100000, "5"):
            with self.subTest(k=value):
                self.assertEqual(client.post("/consult", json={"question": "Trial report", "k": value}).status_code, 422)
        self.store.assert_not_called()

    def test_chart_only_can_retrieve_evidence_for_a_second_diagnosis(self):
        self.respond('{"steps": []}')
        chart = self.mock("cdss.pipeline.build_card")
        chart.return_value = PatientCard(subject_id="demo", hadm_id="admission",
                                        diagnoses=["Unrelated diagnosis", "Trial report"])
        result = consult(subject_id="demo", settings=self.settings)
        self.assertEqual({source.id for source in result.sources}, {"E1", "E2"})
        self.create.assert_called_once()

    def test_generic_question_wording_does_not_block_relevant_evidence(self):
        self.respond('{"steps": []}')
        result = consult("Treatment considerations from the trial report", settings=self.settings)
        self.assertTrue(result.sources)
        self.create.assert_called_once()


class MedicationCheckTest(unittest.TestCase):
    def test_unavailable_and_unmatched_are_not_clean_checks(self):
        settings = get_settings()
        graph = GraphClient(settings.neo4j_uri, settings.neo4j_user, "", settings.primekg_dir)
        graph._names = {"Disease": [], "Drug": ["heparin"]}
        self.assertEqual(graph.subgraph([], ["heparin"]).medication_check.status, "unavailable")
        self.assertEqual(graph.subgraph([], ["unrecognized-test-name"]).medication_check.status, "incomplete")
        self.assertEqual(graph.subgraph([], []).medication_check.status, "not_run")
