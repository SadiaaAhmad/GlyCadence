"""PostgreSQL-backed RAG chunk store with strict per-patient metadata isolation."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import threading
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    ClinicalRecord,
    GlucoseReading,
    Meal,
    Medication,
    Patient,
    PatientMemory,
    PatientPreferences,
    WellbeingRecord,
)
from app.models.rag import RagChunk
from app.rag.chunker import chunk_text, compute_token_freqs
from app.rag.embeddings import embed_text
from app.rag.knowledge_base import AUTHORITATIVE_DOCUMENTS

logger = logging.getLogger(__name__)

_TABLE_READY = False
_GLOBAL_INDEXED = False
_INDEX_LOCK = threading.Lock()


def ensure_rag_table(db: Session) -> None:
    global _TABLE_READY
    if _TABLE_READY:
        return
    try:
        RagChunk.__table__.create(bind=db.get_bind(), checkfirst=True)
        _TABLE_READY = True
    except Exception as exc:
        logger.warning("Could not ensure rag_chunks table: %s", exc)


def ensure_global_knowledge_indexed(db: Session, *, force: bool = False) -> int:
    """Ingest and index all authoritative clinical & nutrition documents into rag_chunks."""
    global _GLOBAL_INDEXED
    ensure_rag_table(db)
    if _GLOBAL_INDEXED and not force:
        existing_count = db.scalars(select(RagChunk.id).where(RagChunk.scope == "global").limit(1)).first()
        if existing_count is not None:
            return 0

    inserted = 0
    now_utc = datetime.now(timezone.utc)
    for doc in AUTHORITATIVE_DOCUMENTS:
        pieces = chunk_text(doc.body, max_words=95, overlap_words=20)
        for idx, piece in enumerate(pieces):
            ckey = f"global:{doc.source_id}:c{idx}"
            existing = db.scalar(select(RagChunk).where(RagChunk.chunk_key == ckey))
            if existing is not None and not force:
                continue
            vec, emb_model = embed_text(f"{doc.title}. {piece}", allow_remote=False)
            tf = compute_token_freqs(f"{doc.title} {' '.join(doc.tags)} {piece}")
            if existing is None:
                db.add(
                    RagChunk(
                        id=uuid.uuid4(),
                        chunk_key=ckey,
                        scope="global",
                        patient_id=None,
                        category=doc.category,
                        source_id=doc.source_id,
                        source_title=doc.title,
                        organization=doc.organization,
                        source_url=doc.url,
                        source_date=doc.published_date,
                        content=piece,
                        token_freqs=tf,
                        embedding=vec,
                        embedding_model=emb_model,
                        metadata_json={"tags": list(doc.tags), "chunk_index": idx},
                        updated_at=now_utc,
                    )
                )
                inserted += 1
            else:
                existing.content = piece
                existing.token_freqs = tf
                existing.embedding = vec
                existing.embedding_model = emb_model
                existing.updated_at = now_utc
                inserted += 1

    if inserted > 0:
        db.commit()
    _GLOBAL_INDEXED = True
    return inserted


import time as _time

_PATIENT_SYNC_COOLDOWN: dict[str, float] = {}


def sync_patient_rag_index(db: Session, patient: Patient) -> int:
    """Re-index this patient's live private records under scope='patient' & patient_id=patient.id."""
    pid_key = str(patient.id)
    now_mono = _time.monotonic()
    last_sync = _PATIENT_SYNC_COOLDOWN.get(pid_key)
    if last_sync is not None and (now_mono - last_sync) < 30.0:
        return 0
    _PATIENT_SYNC_COOLDOWN[pid_key] = now_mono
    ensure_rag_table(db)
    now_utc = datetime.now(timezone.utc)

    prefs = db.scalar(select(PatientPreferences).where(PatientPreferences.patient_id == patient.id))
    latest_lab = db.scalar(
        select(ClinicalRecord)
        .where(ClinicalRecord.patient_id == patient.id)
        .order_by(ClinicalRecord.recorded_at.desc())
        .limit(1)
    )
    readings = list(
        db.scalars(
            select(GlucoseReading)
            .where(GlucoseReading.patient_id == patient.id)
            .order_by(GlucoseReading.recorded_at.desc())
            .limit(30)
        ).all()
    )
    meals = list(
        db.scalars(
            select(Meal)
            .where(Meal.patient_id == patient.id)
            .order_by(Meal.logged_at.desc())
            .limit(10)
        ).all()
    )
    meds = list(
        db.scalars(
            select(Medication).where(Medication.patient_id == patient.id, Medication.is_active.is_(True))
        ).all()
    )
    wellbeing = list(
        db.scalars(
            select(WellbeingRecord)
            .where(WellbeingRecord.patient_id == patient.id)
            .order_by(WellbeingRecord.logged_at.desc())
            .limit(8)
        ).all()
    )
    memories = list(
        db.scalars(
            select(PatientMemory)
            .where(PatientMemory.patient_id == patient.id, PatientMemory.deleted_at.is_(None))
            .order_by(PatientMemory.created_at.desc())
            .limit(12)
        ).all()
    )

    restrictions = list(patient.dietary_restrictions or [])
    if prefs and prefs.vegetarian and "vegetarian" not in [r.lower() for r in restrictions]:
        restrictions.append("vegetarian")

    profile_parts = [
        f"Patient {patient.display_name}, diabetes type {patient.diabetes_type}",
        f"age {patient.age}" if patient.age else "",
        f"sex {patient.sex}" if patient.sex else "",
        f"dietary restrictions/allergies: {', '.join(restrictions)}" if restrictions else "no recorded allergies",
        f"cuisine preference: {patient.cultural_cuisine_pref or 'Pakistani'}",
        f"city: {prefs.city}" if prefs else "",
        f"budget tier: {prefs.budget_tier}" if prefs else "",
        f"target glucose range: {int(prefs.target_low_mg_dl)}-{int(prefs.target_high_mg_dl)} mg/dL" if prefs else "target glucose range: 70-180 mg/dL",
    ]
    if latest_lab:
        if latest_lab.hba1c_pct is not None:
            profile_parts.append(f"latest HbA1c {latest_lab.hba1c_pct}%")
        if latest_lab.egfr is not None:
            profile_parts.append(f"latest kidney eGFR {latest_lab.egfr} mL/min/1.73m2")
        if latest_lab.bmi is not None:
            profile_parts.append(f"BMI {latest_lab.bmi}")

    patient_docs: list[tuple[str, str, str, str]] = [
        (
            "profile",
            "profile",
            "Patient Health Profile & Dietary Restrictions",
            ". ".join(p for p in profile_parts if p) + ".",
        )
    ]

    if readings:
        vals = [float(r.glucose_mg_dl) for r in readings]
        avg_v = round(sum(vals) / len(vals), 1)
        highs = sum(1 for v in vals if v >= 180)
        lows = sum(1 for v in vals if v < 70)
        patient_docs.append(
            (
                "glucose",
                "glycemic_targets",
                "Patient Recent Glucose Readings (CGM & Daily Pulse)",
                f"Latest reading: {round(vals[0])} mg/dL ({readings[0].reading_type}) on {readings[0].recorded_at.date()}. "
                f"Across last {len(vals)} readings: average {avg_v} mg/dL, {highs} readings >=180 mg/dL, {lows} readings <70 mg/dL.",
            )
        )

    if meds:
        med_lines = [
            f"{m.medication_name} {m.recorded_dose or ''} ({m.drug_class or 'other'}, {m.prescribed_schedule or 'daily'})".strip()
            for m in meds
        ]
        patient_docs.append(
            (
                "medications",
                "medications",
                "Patient Active Medications",
                "Active prescribed medicines: " + "; ".join(med_lines) + ".",
            )
        )

    if meals:
        meal_lines = [f"{m.meal_type}: {m.description}" for m in meals[:6]]
        patient_docs.append(
            (
                "meals",
                "nutrition",
                "Patient Recent Logged Meals",
                "Recently logged meals: " + "; ".join(meal_lines) + ".",
            )
        )

    if wellbeing:
        wb_lines = []
        for w in wellbeing[:5]:
            parts = [str(w.logged_at.date())]
            if w.stress_score is not None:
                parts.append(f"stress {w.stress_score}/5")
            if w.fatigue_score is not None:
                parts.append(f"fatigue {w.fatigue_score}/5")
            if w.sleep_hours is not None:
                parts.append(f"sleep {w.sleep_hours}h")
            if w.mood_notes:
                parts.append(f"note: {w.mood_notes[:100]}")
            wb_lines.append(" ".join(parts))
        patient_docs.append(
            (
                "wellbeing",
                "wellbeing",
                "Patient Recent Wellbeing & Symptom Notes",
                "Recent wellbeing check-ins: " + "; ".join(wb_lines) + ".",
            )
        )

    if memories:
        mem_text = "; ".join(m.fact_text for m in memories[:10])
        patient_docs.append(
            (
                "memory",
                "profile",
                "Patient Saved Personal Memory & Daily Pulse Notes",
                f"Remembered patient context: {mem_text}.",
            )
        )

    # Replace only this patient's chunks cleanly under a lock to prevent concurrent tab UniqueViolation
    with _INDEX_LOCK:
        db.execute(delete(RagChunk).where(RagChunk.scope == "patient", RagChunk.patient_id == patient.id))
        db.flush()
        count = 0
        for suffix, cat, title, body in patient_docs:
            ckey = f"patient:{patient.id}:{suffix}"
            vec, emb_model = embed_text(f"{title}. {body}", allow_remote=False)
            tf = compute_token_freqs(f"{title} {body}")
            db.add(
                RagChunk(
                    id=uuid.uuid4(),
                    chunk_key=ckey,
                    scope="patient",
                    patient_id=patient.id,
                    category=cat,
                    source_id=f"patient-record-{suffix}",
                    source_title=title,
                    organization="Patient Personal Record (Private)",
                    source_url="",
                    source_date=now_utc.date().isoformat(),
                    content=body,
                    token_freqs=tf,
                    embedding=vec,
                    embedding_model=emb_model,
                    metadata_json={"diabetes_type": patient.diabetes_type, "restrictions": restrictions},
                    updated_at=now_utc,
                )
            )
            count += 1

        db.commit()
    return count
