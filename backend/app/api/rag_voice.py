"""Dedicated RAG query/reindex & AI Voice Walkthrough endpoints."""

from __future__ import annotations

from typing import Annotated, Literal
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.llm import _is_gemini_key_usable, synthesize_plain_text
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user, require_patient_access
from app.models import ClinicalRecord, GlucoseReading, PatientPreferences, User
from app.rag.reliability import verify_rag_recommendation
from app.rag.retriever import retrieve_hybrid
from app.rag.vector_store import ensure_global_knowledge_indexed, sync_patient_rag_index

router = APIRouter(prefix="/patients/{patient_id}", tags=["RAG & Voice"])


class RagQueryRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1500)
    categories: list[str] | None = None
    top_k: int = Field(default=5, ge=1, le=10)
    mode: Literal["auto", "gemini", "deterministic_fallback"] = "auto"


class VoiceWalkthroughRequest(BaseModel):
    topic: str = Field(default="overall care summary", max_length=300)
    domain: Literal["chat", "meals", "medications", "exercise", "wellbeing", "ramadan", "overall"] = "overall"
    last_answer: str | None = Field(default=None, max_length=2000)


@router.post("/rag/reindex")
def reindex_patient_rag(
    patient_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    global_n = ensure_global_knowledge_indexed(db, force=False)
    patient_n = sync_patient_rag_index(db, patient)
    return {
        "patient_id": str(patient.id),
        "global_chunks_indexed": global_n,
        "patient_chunks_indexed": patient_n,
        "status": "indexed",
    }


@router.post("/rag/query")
def query_patient_rag(
    patient_id: uuid.UUID,
    payload: RagQueryRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """End-to-end grounded RAG query with hybrid retrieval, reranking, verification & voice walkthrough."""
    patient = require_patient_access(patient_id, current_user, db, write=False)
    prefs = db.scalar(select(PatientPreferences).where(PatientPreferences.patient_id == patient.id))
    latest_g = db.scalar(
        select(GlucoseReading)
        .where(GlucoseReading.patient_id == patient.id)
        .order_by(GlucoseReading.recorded_at.desc())
        .limit(1)
    )
    latest_lab = db.scalar(
        select(ClinicalRecord)
        .where(ClinicalRecord.patient_id == patient.id)
        .order_by(ClinicalRecord.recorded_at.desc())
        .limit(1)
    )

    chunks = retrieve_hybrid(
        db,
        patient=patient,
        query=payload.query,
        categories=payload.categories,
        top_k=payload.top_k,
        include_patient_records=True,
        refresh_patient=True,
    )

    rag_context = "\n".join(
        f"[{c.citation_id}] ({c.source_title}, {c.organization}, {c.source_date}): {c.snippet}"
        for c in chunks
    )

    answer = ""
    execution_mode = "deterministic_fallback"
    settings = get_settings()
    if payload.mode != "deterministic_fallback" and _is_gemini_key_usable(settings.gemini_api_key):
        prompt = (
            f"You are Cadie, an evidence-grounded diabetes assistant for {patient.display_name} ({patient.diabetes_type}).\n"
            f"Question: {payload.query}\n"
            f"Dietary restrictions: {', '.join(patient.dietary_restrictions or []) or 'none'}\n"
            "STRICT GROUNDING: Answer ONLY from the retrieved chunks below, cite them like [C1], [C2], "
            "and explicitly say if any personal detail is missing rather than guessing. Never diagnose or change doses.\n"
            f"Retrieved Context:\n{rag_context}"
        )
        ok, txt, _ = synthesize_plain_text(prompt, api_key=settings.gemini_api_key or "", model=settings.gemini_model)
        if ok and txt:
            answer = txt
            execution_mode = "gemini"

    if not answer:
        if chunks:
            answer = " ".join(f"[{c.citation_id}] {c.snippet}" for c in chunks[:2])
        else:
            answer = "I do not have enough verified clinical or personal records yet to answer that accurately. Please log more daily readings or consult your doctor."

    verification = verify_rag_recommendation(
        domain="chat",
        text=answer,
        retrieved_chunks=chunks,
        diabetes_type=patient.diabetes_type,
        dietary_restrictions=list(patient.dietary_restrictions or []),
        vegetarian=bool(prefs.vegetarian) if prefs else False,
        latest_glucose_mg_dl=latest_g.glucose_mg_dl if latest_g else None,
        egfr=latest_lab.egfr if latest_lab else None,
    )

    return {
        "patient_id": str(patient.id),
        "query": payload.query,
        "answer": answer,
        "execution_mode": execution_mode,
        "verification": verification,
        "voice_walkthrough": verification["voice_walkthrough"],
    }


@router.post("/voice/walkthrough")
def generate_voice_walkthrough(
    patient_id: uuid.UUID,
    payload: VoiceWalkthroughRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """Produce a clear spoken-English walkthrough explaining what data was retrieved, why, and its verification status."""
    patient = require_patient_access(patient_id, current_user, db, write=False)
    prefs = db.scalar(select(PatientPreferences).where(PatientPreferences.patient_id == patient.id))
    latest_g = db.scalar(
        select(GlucoseReading)
        .where(GlucoseReading.patient_id == patient.id)
        .order_by(GlucoseReading.recorded_at.desc())
        .limit(1)
    )
    latest_lab = db.scalar(
        select(ClinicalRecord)
        .where(ClinicalRecord.patient_id == patient.id)
        .order_by(ClinicalRecord.recorded_at.desc())
        .limit(1)
    )

    cat_map = {
        "meals": ["nutrition", "glycemic_targets"],
        "medications": ["medications", "glycemic_targets"],
        "exercise": ["exercise", "glycemic_targets"],
        "wellbeing": ["wellbeing"],
        "ramadan": ["ramadan", "medications"],
        "chat": None,
        "overall": ["glycemic_targets", "nutrition", "medications", "exercise"],
    }
    chunks = retrieve_hybrid(
        db,
        patient=patient,
        query=f"{payload.domain} {payload.topic}",
        categories=cat_map.get(payload.domain),
        top_k=4,
        include_patient_records=True,
        refresh_patient=True,
    )
    ver = verify_rag_recommendation(
        domain=payload.domain if payload.domain != "overall" else "chat",
        text=payload.last_answer or payload.topic,
        retrieved_chunks=chunks,
        diabetes_type=patient.diabetes_type,
        dietary_restrictions=list(patient.dietary_restrictions or []),
        vegetarian=bool(prefs.vegetarian) if prefs else False,
        latest_glucose_mg_dl=latest_g.glucose_mg_dl if latest_g else None,
        egfr=latest_lab.egfr if latest_lab else None,
    )
    spoken = ver["voice_walkthrough"]
    if payload.last_answer:
        spoken = f"Summary of my recommendation: {payload.last_answer[:320]}. {spoken}"

    return {
        "patient_id": str(patient.id),
        "spoken_script": spoken,
        "verification": ver,
    }
