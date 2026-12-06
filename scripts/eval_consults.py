"""Smoke-evaluate generated consults against the running API or Next.js proxy."""

import argparse
import json
from time import perf_counter

import httpx

DEMO_QUESTION = (
    "Which hemodynamic measures did the systematic review report when evaluating response to pulmonary "
    "arterial hypertension therapy in moderate to severe portopulmonary hypertension?"
)


def check(case, result):
    if result["mode"] != "llm":
        return False
    if case != "relevant":
        return result["evidence_status"] in {"no_relevant_evidence", "unsupported"} and not any(
            item["support"] == "supported" for item in result["claims"]
        )
    sources = {source["id"]: source for source in result["sources"]}
    accepted = [claim for claim in result["claims"] if claim["support"] == "supported"]
    return (result["evidence_status"] == "supported" and bool(accepted)
            and all(claim["citation_ids"] and all(
                sources.get(citation, {}).get("url", "").endswith("/36467076/")
                and sources[citation].get("excerpt") for citation in claim["citation_ids"]
            ) for claim in accepted)
            and any(term in " ".join(claim["text"] for claim in accepted).lower()
                    for term in ("mpap", "pvr", "cardiac output", "cardiac index", "pulmonary arterial pressure"))
            and result["medication_check"]["status"] == "incomplete"
            and any({ix["drug_a"].lower(), ix["drug_b"].lower()} == {"morphine", "trazodone"}
                    for ix in result["interactions"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000/consult", help="Full consult endpoint URL.")
    args = parser.parse_args()
    cases = {
        "relevant": {"question": DEMO_QUESTION, "subject_id": "10000032"},
        "weak": {"question": "What evidence informs management of acute kidney injury in cirrhosis?"},
        "out_of_scope": {"question": "How do I replace the timing belt on a vintage tractor?"},
    }
    outcomes = []
    with httpx.Client(timeout=180) as client:
        for case, body in cases.items():
            start = perf_counter()
            try:
                response = client.post(args.url, json=body | {"k": 5})
                response.raise_for_status()
                result = response.json()
                if "evidence_status" not in result:
                    outcome = {"passed": False, "error": "Consult API is missing evidence_status. Restart the current FastAPI checkout."}
                else:
                    outcome = {"passed": bool(check(case, result)), "evidence_status": result["evidence_status"],
                               "citations": [claim["citation_ids"] for claim in result["claims"] if claim["support"] == "supported"],
                               "medication_check": result["medication_check"], "recommendation": result["recommendation"]}
            except httpx.HTTPError as exc:
                outcome = {"passed": False, "error": str(exc)}
            outcome.update(case=case, seconds=round(perf_counter() - start, 2))
            outcomes.append(outcome)
            print(json.dumps(outcome), flush=True)
    if not all(outcome["passed"] for outcome in outcomes):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
