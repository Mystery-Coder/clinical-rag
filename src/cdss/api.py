"""Local consult API and the single clinician page."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from cdss.config import get_settings
from cdss.index.relevance import diagnosis_search_text
from cdss.patient.mimic import list_patients
from cdss.pipeline import (
    ConsultResources,
    MissingIndex,
    MissingPatient,
    consult,
    consult_with_resources,
    warm_models,
)
from cdss.schemas import ConsultRequest

logger = logging.getLogger("uvicorn.error")
_PAGE = Path(__file__).resolve().parents[2] / "static" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Warming up the MedCPT query encoder and DeBERTa verifier...")
    warm_models()
    logger.info("Local models ready.")
    with ConsultResources(get_settings()) as resources:
        resources.warm()
        logger.info("Backend startup complete. Ready for consults.")
        yield {"consult_resources": resources}


app = FastAPI(title="Clinical decision support", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def page():
    return FileResponse(_PAGE)


@app.get("/patients")
def patients_endpoint():
    try:
        patients = list_patients(get_settings().mimic_dir)
        for patient in patients:
            patient.focus_questions = {
                diagnosis: f"What evidence is available for {diagnosis_search_text(diagnosis).lower()}?"
                for diagnosis in patient.diagnoses
            }
        return {"patients": [patient.model_dump() for patient in patients]}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/consult")
def consult_endpoint(body: ConsultRequest, request: Request):
    try:
        resources = getattr(request.state, "consult_resources", None)
        if resources is None:
            result = consult(body.question, body.subject_id, body.k)
        else:
            result = consult_with_resources(resources, body.question, body.subject_id, body.k)
    except MissingPatient as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except MissingIndex as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result
