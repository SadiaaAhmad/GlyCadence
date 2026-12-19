from datetime import datetime, timezone
from typing import Annotated, Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.specialists import (
    build_adaptive_wellbeing_questions,
    compute_idf_dar_risk,
    run_dose_diary_agent,
    run_kindred_agent,
    run_mover_agent,
    run_plate_agent,
    run_rhythm_agent,
    run_roza_guide_agent,
    run_visit_notes_agent,
)
from app.core.database import get_db
from app.core.security import get_current_user, require_patient_access
from app.models import (
    ActivityRecord,
    GlucoseReading,
    Meal,
    Medication,
    MedicationEvent,
    MedicationStock,
    PatientPreferences,
    User,
    WellbeingRecord,
)

router = APIRouter(prefix="/patients/{patient_id}", tags=["Care Tools"])


class MedLogRequest(BaseModel):
    medication_id: str
    status: Literal["taken", "delayed", "missed", "skipped"] = "taken"
    notes: str | None = None


class MedStockUpdateRequest(BaseModel):
    medication_id: str
    units_on_hand: float = Field(ge=0.0, le=1000.0)


class CheckinCreateRequest(BaseModel):
    stress_score: int = Field(ge=1, le=5)
    fatigue_score: int = Field(ge=1, le=5)
    sleep_hours: float = Field(ge=0.0, le=24.0)
    sleep_quality: int = Field(ge=1, le=5)
    illness_flag: bool = False
    mood_notes: str | None = Field(default=None, max_length=500)


class DDS2Request(BaseModel):
    feeling_overwhelmed_1_to_6: int = Field(ge=1, le=6)
    failing_routine_1_to_6: int = Field(ge=1, le=6)


class FastingRiskCheckRequest(BaseModel):
    egfr: float | None = Field(default=None, ge=5.0, le=150.0)
    pregnant: bool = False
    extra_recent_hypos: int = Field(default=0, ge=0, le=20)


class PreferencesUpdateRequest(BaseModel):
    vegetarian: bool | None = None
    budget_tier: Literal["low", "medium", "high"] | None = None
    city: str | None = Field(default=None, max_length=64)
    gentle_mode: bool | None = None
    language: Literal["en", "roman_urdu"] | None = None
    target_low_mg_dl: float | None = Field(default=None, ge=55.0, le=110.0)
    target_high_mg_dl: float | None = Field(default=None, ge=120.0, le=260.0)
    emergency_contact_name: str | None = Field(default=None, max_length=128)
    emergency_contact_phone: str | None = Field(default=None, max_length=64)


def _load_core(db: Session, patient_id: uuid.UUID):
    readings = list(
        reversed(
            db.scalars(
                select(GlucoseReading)
                .where(GlucoseReading.patient_id == patient_id)
                .order_by(GlucoseReading.recorded_at.desc())
                .limit(200)
            ).all()
        )
    )
    meals = list(
        db.scalars(
            select(Meal).where(Meal.patient_id == patient_id).order_by(Meal.logged_at.desc()).limit(25)
        ).all()
    )
    meds = list(
        db.scalars(select(Medication).where(Medication.patient_id == patient_id, Medication.is_active.is_(True))).all()
    )
    med_events = list(
        db.scalars(
            select(MedicationEvent)
            .where(MedicationEvent.patient_id == patient_id)
            .order_by(MedicationEvent.event_time.desc())
            .limit(40)
        ).all()
    )
    wellbeing = list(
        db.scalars(
            select(WellbeingRecord)
            .where(WellbeingRecord.patient_id == patient_id)
            .order_by(WellbeingRecord.logged_at.desc())
            .limit(20)
        ).all()
    )
    return readings, meals, meds, med_events, wellbeing


import time as _time

_OVERVIEW_CACHE: dict[tuple, tuple[float, dict]] = {}


@router.get("/overview")
def get_today_overview(
    patient_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    readings, meals, meds, med_events, wellbeing = _load_core(db, patient.id)
    from datetime import timedelta as _td
    from app.models import PatientMemory as _PM

    latest_mem_id = db.scalar(
        select(_PM.id)
        .where(_PM.patient_id == patient.id, _PM.deleted_at.is_(None))
        .order_by(_PM.created_at.desc())
        .limit(1)
    )
    local_hr = (datetime.now(timezone.utc) + _td(hours=5)).hour
    ov_key = (
        str(patient.id),
        str(readings[-1].id) if readings else "none",
        str(meals[0].id) if meals else "none",
        len(med_events),
        len(wellbeing),
        str(latest_mem_id) if latest_mem_id else "none",
        local_hr,
    )
    cached_ov = _OVERVIEW_CACHE.get(ov_key)
    if cached_ov and (_time.monotonic() - cached_ov[0]) < 300.0:
        return cached_ov[1]

    recent_readings = readings[-300:]
    recent_meals = meals[:15]
    rhy = run_rhythm_agent(db, patient, recent_readings)
    plt = run_plate_agent(db, patient, recent_readings, recent_meals, meds)
    dose = run_dose_diary_agent(db, patient, meds, med_events)
    kin = run_kindred_agent(db, patient, recent_readings, wellbeing)

    rhy_card = next((c for c in rhy.get("cards", []) if c.get("type") == "glucose_summary_card"), {})
    meal_cards = [c for c in plt.get("cards", []) if c.get("type") == "meal_card"]

    # Dynamic slot + window based on local time (PKT UTC+5)
    from datetime import timedelta
    from app.api.meals_catalog import compute_personalized_meal_plan
    from app.services.patient_learning import build_learned_patient_profile

    local_now = datetime.now(timezone.utc) + timedelta(hours=5)
    hr = local_now.hour
    if hr < 11:
        cur_slot, cur_win = "breakfast", "8:00 AM – 9:00 AM"
    elif hr < 16:
        cur_slot, cur_win = "lunch", "1:00 PM – 2:00 PM"
    elif hr < 18:
        cur_slot, cur_win = "snack", "4:30 PM – 5:30 PM"
    else:
        cur_slot, cur_win = "dinner", "7:30 PM – 8:30 PM"

    # Use the EXACT SAME personalized My Plan for Up Next Today!
    unified_plan = None
    try:
        unified_plan = compute_personalized_meal_plan(db, patient)
    except Exception:
        unified_plan = None

    plan_slot_obj = None
    plan_top_recipe = None
    if unified_plan and unified_plan.get("slots"):
        plan_slot_obj = next((s for s in unified_plan["slots"] if s.get("slot") == cur_slot), unified_plan["slots"][0])
        recs_u = (plan_slot_obj.get("recommended_recipes") or []) if plan_slot_obj else []
        if recs_u:
            plan_top_recipe = recs_u[0]

    slot_meal = next((c for c in meal_cards if c.get("slot") == cur_slot), meal_cards[0] if meal_cards else None)

    today_utc_date = datetime.now(timezone.utc).date()
    today_med_ev = next((e for e in med_events if e.event_time.date() == today_utc_date), None)
    if not meds:
        med_title, med_win = "Add your medicines", "Tap Medicines to track doses"
    elif today_med_ev:
        med_title = meds[0].medication_name
        med_win = f"Today: {today_med_ev.status} ({meds[0].prescribed_schedule or 'scheduled'})"
    else:
        med_title = meds[0].medication_name
        med_win = meds[0].prescribed_schedule or "Due today"

    learned_profile = build_learned_patient_profile(db, patient)
    today_wb = next((w for w in wellbeing if w.logged_at.date() == today_utc_date), None)
    if today_wb and today_wb.stress_score and today_wb.fatigue_score:
        wb_title = "Talk with Kindred"
        wb_win = f"Checked in · Stress {today_wb.stress_score}/5 · Fatigue {today_wb.fatigue_score}/5"
    elif learned_profile.get("emotional_themes"):
        wb_title = "Talk with Kindred"
        wb_win = "Tap to continue your wellbeing check-in"
    else:
        wb_title = "Talk with Kindred"
        wb_win = "Tap to chat about mood, stress & sleep"

    latest_v = round(recent_readings[-1].glucose_mg_dl) if recent_readings else None
    tir_v = rhy_card.get("tir_pct")
    if latest_v is not None:
        if latest_v < 70:
            greeting_line = f"Latest sugar is {latest_v} mg/dL (low) — take 15g fast sugar and recheck in 15 min."
        elif latest_v >= 180:
            greeting_line = f"Latest sugar is {latest_v} mg/dL (high) — lighter low-GL meals & hydration today."
        else:
            greeting_line = f"Latest sugar is {latest_v} mg/dL (in target{f' · {tir_v}% TIR' if tir_v is not None else ''}) — keep it steady!"
    else:
        greeting_line = "Log your Morning, Mid-Day, or Night sugar to personalize your day."

    if plan_top_recipe is not None:
        next_meal_title = str(plan_top_recipe.get("name") or f"Balanced {cur_slot}")
        next_meal_win = (
            f"{plan_slot_obj.get('suggested_window', cur_win)} · {plan_top_recipe.get('fit_note')}"
            if plan_top_recipe.get("fit_note")
            else str(plan_slot_obj.get("suggested_window", cur_win))
        )
        next_meal_rid = plan_top_recipe.get("id")
    else:
        next_meal_title = slot_meal["name"] if slot_meal else f"Balanced {cur_slot}"
        next_meal_win = (
            f"{cur_win} · Low-GL pick (sugar {latest_v})"
            if (latest_v is not None and latest_v >= 180)
            else (f"{cur_win} · Steady carb+protein (sugar {latest_v})" if (latest_v is not None and latest_v < 80) else cur_win)
        )
        next_meal_rid = slot_meal["recipe_id"] if slot_meal else None

    out_ov = {
        "patient_id": str(patient.id),
        "display_name": patient.display_name,
        "cohort_type": patient.cohort_type,
        "greeting_line": greeting_line,
        "hero": rhy_card,
        "next_up": [
            {
                "slot": f"Next {cur_slot.title()}",
                "title": next_meal_title,
                "window": next_meal_win,
                "recipe_id": next_meal_rid,
                "recipe": plan_top_recipe,
            },
            {
                "slot": "Next Medicine",
                "title": med_title,
                "window": med_win,
            },
            {
                "slot": "Wellbeing",
                "title": wb_title,
                "window": wb_win,
            },
        ],
        "featured_suggestion": (unified_plan or {}).get("glucose_analysis") or (plt["findings"][0]["rendered_text"] if plt.get("findings") else ""),
        "featured_recipe": plan_top_recipe or (meal_cards[0] if meal_cards else None),
        "wellbeing_note": kin["findings"][0]["rendered_text"] if kin.get("findings") else "",
        "med_note": dose["findings"][0]["rendered_text"] if dose.get("findings") else "",
    }
    _OVERVIEW_CACHE[ov_key] = (_time.monotonic(), out_ov)
    return out_ov


_MEDS_CACHE: dict[tuple, tuple[float, dict]] = {}
_EXERCISE_CACHE: dict[tuple, tuple[float, dict]] = {}


@router.get("/medicines/summary")
def get_medicines_summary(
    patient_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    meds = list(db.scalars(select(Medication).where(Medication.patient_id == patient.id, Medication.is_active.is_(True))).all())
    events = list(db.scalars(select(MedicationEvent).where(MedicationEvent.patient_id == patient.id).order_by(MedicationEvent.event_time.desc()).limit(30)).all())
    readings_all = list(
        reversed(
            db.scalars(
                select(GlucoseReading)
                .where(GlucoseReading.patient_id == patient.id)
                .order_by(GlucoseReading.recorded_at.desc())
                .limit(200)
            ).all()
        )
    )
    meds_key = (
        str(patient.id),
        str(readings_all[-1].id) if readings_all else "none",
        len(meds),
        str(events[0].id) if events else "none",
    )
    cached_m = _MEDS_CACHE.get(meds_key)
    if cached_m and (_time.monotonic() - cached_m[0]) < 300.0:
        return cached_m[1]

    stocks = {
        s.medication_id: s
        for s in db.scalars(select(MedicationStock).where(MedicationStock.medication_id.in_([m.id for m in meds]))).all()
    } if meds else {}

    dose_res = run_dose_diary_agent(db, patient, meds, events)
    rhy_res = run_rhythm_agent(db, patient, readings_all)
    glucose_links = [f["rendered_text"] for f in rhy_res.get("findings", []) if f.get("kind") in ("low_risk", "low_risk_reassurance", "today_snapshot")]
    from app.models import ClinicalRecord
    from app.rag.reliability import verify_rag_recommendation
    from app.rag.retriever import retrieve_hybrid

    latest_lab = db.scalar(
        select(ClinicalRecord)
        .where(ClinicalRecord.patient_id == patient.id)
        .order_by(ClinicalRecord.recorded_at.desc())
        .limit(1)
    )
    egfr = latest_lab.egfr if latest_lab else None
    med_query = (
        f"diabetes medication guidance for {patient.diabetes_type} "
        + " ".join(f"{m.medication_name} {m.drug_class or ''}" for m in meds)
        + (f" kidney eGFR {round(egfr)}" if egfr is not None else "")
    )
    rag_chunks = retrieve_hybrid(
        db,
        patient=patient,
        query=med_query,
        categories=["medications", "glycemic_targets"],
        top_k=3,
        include_patient_records=True,
        refresh_patient=False,
    )

    def _explain_from_rag(drug_class: str | None, med_name: str) -> str:
        needle = (drug_class or med_name).lower()
        for ch in rag_chunks:
            if ch.scope == "global" and any(tok in ch.snippet.lower() for tok in needle.split() if len(tok) >= 4):
                return f"{ch.snippet.split('.')[0].strip()}. [{ch.citation_id}: {ch.organization}]"
        return "Prescribed by your clinician; review mechanism and timing with your doctor before any change."

    med_items = []
    for m in meds:
        st = stocks.get(m.id)
        days_left = int(st.units_on_hand // st.daily_units) if st else None
        med_items.append(
            {
                "id": str(m.id),
                "name": m.medication_name,
                "drug_class": m.drug_class,
                "dose": m.recorded_dose,
                "schedule": m.prescribed_schedule,
                "plain_explanation": _explain_from_rag(m.drug_class, m.medication_name),
                "hypo_risk": any(k in (m.drug_class or "").lower() or k in m.medication_name.lower() for k in ("sulfonylurea", "gliclazide", "insulin")),
                "units_on_hand": st.units_on_hand if st else None,
                "days_left": days_left,
            }
        )

    vals = [float(r.glucose_mg_dl) for r in readings_all]
    latest_v = vals[-1] if vals else None
    avg_g = round(sum(vals) / len(vals), 1) if vals else None
    highs = sum(1 for v in vals if v >= 180)
    lows = sum(1 for v in vals if v < 70)
    has_metformin = any("metformin" in m.medication_name.lower() or (m.drug_class or "").lower() == "biguanide" for m in meds)
    has_hypo_med = any(item["hypo_risk"] for item in med_items)
    safety_disclaimer = "Discuss with and get a prescription from your doctor before starting or changing any medicine."
    agent_recommendations: list[dict] = []

    if patient.diabetes_type == "T1D":
        agent_recommendations.append(
            {
                "title": "Type 1 diabetes insulin regimen review",
                "option_class": "Basal-bolus insulin or insulin pump (ADA 2025)",
                "why": f"For T1D, exogenous insulin is essential (observed {len(vals)} readings, average {avg_g} mg/dL, {lows} lows, {highs} highs). Oral T2D agents alone cannot replace insulin.",
                "disclaimer": safety_disclaimer,
            }
        )
    elif egfr is not None and egfr < 30:
        agent_recommendations.append(
            {
                "title": "Renal-safe medication review (eGFR < 30)",
                "option_class": "Avoid Metformin; discuss renal-adjusted therapy with nephrology/endocrinology",
                "why": f"Latest recorded kidney eGFR is {round(egfr)} mL/min/1.73m2 (<30), where ADA 2025 guidelines contraindicate Metformin.",
                "disclaimer": safety_disclaimer,
            }
        )
    elif not meds:
        agent_recommendations.append(
            {
                "title": f"Personalized first-line discussion for {patient.diabetes_type}",
                "option_class": "Lifestyle + Metformin or cardiorenal option (per ADA 2025)",
                "why": (
                    f"Recent average is {avg_g} mg/dL across {len(vals)} readings ({highs} >= 180 mg/dL)"
                    + (f", eGFR {round(egfr)}." if egfr is not None else ". Add kidney eGFR lab if available.")
                    if avg_g is not None
                    else "Log Morning, Mid-Day, and Night readings in Daily Pulse so Dose Diary can personalize discussion points."
                ),
                "disclaimer": safety_disclaimer,
            }
        )
    else:
        if highs > 0 or (avg_g is not None and avg_g >= 154):
            agent_recommendations.append(
                {
                    "title": "Review post-meal & fasting spikes with your clinician",
                    "option_class": "SGLT2i / GLP-1 RA or meal-timing review (ADA 2025)" if has_metformin else "First-line Biguanide or meal-timed therapy review",
                    "why": f"Observed {highs} readings >= 180 mg/dL (average {avg_g} mg/dL)" + (f" with eGFR {round(egfr)}." if egfr is not None else "."),
                    "disclaimer": safety_disclaimer,
                }
            )
        if lows > 0 and has_hypo_med:
            agent_recommendations.append(
                {
                    "title": "Check for low-sugar safety buffer",
                    "option_class": "Sulfonylurea / Insulin dose timing review (ADA 2025)",
                    "why": f"Detected {lows} low readings (< 70 mg/dL) while taking a low-sugar-capable medicine. Never skip meals after dosing.",
                    "disclaimer": safety_disclaimer,
                }
            )
        if not agent_recommendations:
            agent_recommendations.append(
                {
                    "title": "Current regimen appears aligned with logged readings",
                    "option_class": "Continue current prescribed plan",
                    "why": f"Average reading is {avg_g} mg/dL with {lows} lows and {highs} highs.",
                    "disclaimer": safety_disclaimer,
                }
            )

    rec_summary_text = " ".join(f"{r['title']}: {r['option_class']}. {r['why']}" for r in agent_recommendations)
    verification = verify_rag_recommendation(
        domain="medications",
        text=rec_summary_text,
        retrieved_chunks=rag_chunks,
        diabetes_type=patient.diabetes_type,
        latest_glucose_mg_dl=latest_v,
        egfr=egfr,
    )

    out_meds = {
        "patient_id": str(patient.id),
        "medications": med_items,
        "recent_events": [
            {
                "id": str(e.id),
                "medication_id": str(e.medication_id) if e.medication_id else None,
                "event_time": e.event_time.isoformat(),
                "status": e.status,
                "notes": e.notes,
            }
            for e in events[:12]
        ],
        "agent_summary": dose_res,
        "glucose_context": glucose_links,
        "agent_recommendations": agent_recommendations,
        "safety_disclaimer": safety_disclaimer,
        "verification": verification,
    }
    _MEDS_CACHE[meds_key] = (_time.monotonic(), out_meds)
    return out_meds


@router.post("/medicines/log")
def log_medicine_dose(
    patient_id: uuid.UUID,
    payload: MedLogRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    med = db.scalar(select(Medication).where(Medication.id == uuid.UUID(payload.medication_id), Medication.patient_id == patient.id))
    if med is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medication not found")
    ev = MedicationEvent(
        id=uuid.uuid4(),
        patient_id=patient.id,
        cohort_type=patient.cohort_type,
        medication_id=med.id,
        event_time=datetime.now(timezone.utc),
        status=payload.status,
        event_source="patient_log",
        notes=payload.notes,
        source_dataset="app_user",
    )
    db.add(ev)
    if payload.status == "taken":
        st = db.scalar(select(MedicationStock).where(MedicationStock.medication_id == med.id))
        if st and st.units_on_hand > 0:
            st.units_on_hand = max(0.0, st.units_on_hand - 1.0)
            st.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "logged", "event_id": str(ev.id)}


@router.get("/wellbeing/summary")
def get_wellbeing_summary(
    patient_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    readings, _, _, _, wellbeing = _load_core(db, patient.id)
    kin = run_kindred_agent(db, patient, readings, wellbeing)
    adaptive_questions = build_adaptive_wellbeing_questions(readings, wellbeing)
    return {
        "patient_id": str(patient.id),
        "checkins": [
            {
                "id": str(w.id),
                "logged_at": w.logged_at.isoformat(),
                "stress_score": w.stress_score,
                "fatigue_score": w.fatigue_score,
                "sleep_hours": w.sleep_hours,
                "sleep_quality": w.sleep_quality,
                "illness_flag": w.illness_flag,
                "mood_notes": w.mood_notes,
            }
            for w in wellbeing[:14]
        ],
        "adaptive_questions": adaptive_questions,
        "agent_summary": kin,
    }


@router.post("/wellbeing/checkins")
def create_wellbeing_checkin(
    patient_id: uuid.UUID,
    payload: CheckinCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    rec = WellbeingRecord(
        id=uuid.uuid4(),
        patient_id=patient.id,
        cohort_type=patient.cohort_type,
        logged_at=datetime.now(timezone.utc),
        stress_score=payload.stress_score,
        fatigue_score=payload.fatigue_score,
        sleep_hours=payload.sleep_hours,
        sleep_quality=payload.sleep_quality,
        illness_flag=payload.illness_flag,
        mood_notes=payload.mood_notes,
        source_dataset="app_user",
    )
    db.add(rec)
    db.commit()
    return {"status": "saved", "id": str(rec.id)}


@router.post("/wellbeing/dds2")
def score_dds2(
    patient_id: uuid.UUID,
    payload: DDS2Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    require_patient_access(patient_id, current_user, db, write=False)
    avg_score = round((payload.feeling_overwhelmed_1_to_6 + payload.failing_routine_1_to_6) / 2.0, 2)
    elevated = avg_score >= 3.0
    return {
        "average_score": avg_score,
        "elevated_distress": elevated,
        "message": (
            "Your score suggests managing diabetes feels heavy right now. Switching on Gentle Mode can reduce alerts, and bringing this up with your doctor may help."
            if elevated
            else "Your current distress score is in the lower range. Keep going at a pace that feels sustainable."
        ),
    }


@router.get("/fasting/plan")
def get_ramadan_plan(
    patient_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    readings, _, meds, _, _ = _load_core(db, patient.id)
    roza = run_roza_guide_agent(db, patient, readings, meds)
    return {"patient_id": str(patient.id), "roza": roza}


@router.post("/fasting/risk-check")
def post_fasting_risk_check(
    patient_id: uuid.UUID,
    payload: FastingRiskCheckRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    readings, _, meds, _, _ = _load_core(db, patient.id)
    uses_insulin = any("insulin" in (m.drug_class or "").lower() or "insulin" in m.medication_name.lower() for m in meds)
    uses_sulfo = any("sulfonylurea" in (m.drug_class or "").lower() or "gliclazide" in m.medication_name.lower() for m in meds)
    hypo_days = len({r.recorded_at.date() for r in readings if r.glucose_mg_dl < 70.0}) + payload.extra_recent_hypos
    return compute_idf_dar_risk(
        diabetes_type=patient.diabetes_type,
        uses_insulin=uses_insulin,
        uses_sulfonylurea=uses_sulfo,
        recent_hypo_count=hypo_days,
        egfr=payload.egfr,
        pregnant=payload.pregnant,
    )


@router.get("/preferences")
def get_preferences(
    patient_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    prefs = db.scalar(select(PatientPreferences).where(PatientPreferences.patient_id == patient.id))
    if prefs is None:
        prefs = PatientPreferences(id=uuid.uuid4(), patient_id=patient.id, cohort_type=patient.cohort_type)
        db.add(prefs)
        db.commit()
        db.refresh(prefs)
    return {
        "patient_id": str(patient.id),
        "vegetarian": prefs.vegetarian,
        "budget_tier": prefs.budget_tier,
        "city": prefs.city,
        "gentle_mode": prefs.gentle_mode,
        "language": prefs.language or "en",
        "target_low_mg_dl": prefs.target_low_mg_dl,
        "target_high_mg_dl": prefs.target_high_mg_dl,
        "emergency_contact_name": prefs.emergency_contact_name,
        "emergency_contact_phone": prefs.emergency_contact_phone,
    }


@router.put("/preferences")
def update_preferences(
    patient_id: uuid.UUID,
    payload: PreferencesUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    prefs = db.scalar(select(PatientPreferences).where(PatientPreferences.patient_id == patient.id))
    if prefs is None:
        prefs = PatientPreferences(id=uuid.uuid4(), patient_id=patient.id, cohort_type=patient.cohort_type)
        db.add(prefs)
    if payload.vegetarian is not None:
        prefs.vegetarian = payload.vegetarian
    if payload.budget_tier is not None:
        prefs.budget_tier = payload.budget_tier
    if payload.city is not None:
        prefs.city = payload.city
    if payload.gentle_mode is not None:
        prefs.gentle_mode = payload.gentle_mode
    if payload.language is not None:
        prefs.language = payload.language
    if payload.target_low_mg_dl is not None:
        prefs.target_low_mg_dl = payload.target_low_mg_dl
    if payload.target_high_mg_dl is not None:
        prefs.target_high_mg_dl = payload.target_high_mg_dl
    if payload.emergency_contact_name is not None:
        prefs.emergency_contact_name = payload.emergency_contact_name
    if payload.emergency_contact_phone is not None:
        prefs.emergency_contact_phone = payload.emergency_contact_phone
    prefs.updated_at = datetime.now(timezone.utc)
    db.commit()
    return get_preferences(patient_id, current_user, db)


@router.get("/visit-report", response_model=None)
def get_visit_report(
    patient_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    format: str = Query(default="json"),
):
    patient = require_patient_access(patient_id, current_user, db, write=False)
    readings, meals, meds, med_events, wellbeing = _load_core(db, patient.id)
    rhy = run_rhythm_agent(db, patient, readings)
    plt = run_plate_agent(db, patient, readings, meals, meds)
    dose = run_dose_diary_agent(db, patient, meds, med_events)
    kin = run_kindred_agent(db, patient, readings, wellbeing)
    roza = run_roza_guide_agent(db, patient, readings, meds)
    mover = run_mover_agent(db, patient, readings, meds)
    vn = run_visit_notes_agent(rhy, plt, dose, kin, roza)

    from app.models import ChatMessage, ChatSession
    from app.services.patient_learning import synthesize_kindred_doctor_insights

    questions = next((c["questions"] for c in vn.get("cards", []) if c.get("type") == "visit_questions_card"), [])
    rhy_card = next((c for c in rhy.get("cards", []) if c.get("type") == "glucose_summary_card"), {})
    mover_card = next((c for c in mover.get("cards", []) if c.get("type") == "exercise_plan_card"), {})

    # Synthesize what Kindred LEARNED from patient conversations & check-ins (never raw chat text!)
    k_sess = db.scalar(
        select(ChatSession)
        .where(ChatSession.patient_id == patient.id, ChatSession.title == KINDRED_SESSION_TITLE)
        .order_by(ChatSession.created_at.asc())
    )
    k_msgs = (
        list(
            db.scalars(
                select(ChatMessage)
                .where(ChatMessage.session_id == k_sess.id)
                .order_by(ChatMessage.created_at.asc())
            ).all()
        )
        if k_sess
        else []
    )
    kindred_insights = synthesize_kindred_doctor_insights(
        db,
        patient=patient,
        wellbeing=wellbeing,
        kindred_messages=k_msgs,
        readings=readings,
    )
    db.commit()

    # Structured check-in metrics (only quantitative check-ins, not raw chat greetings)
    wellbeing_notes = [
        {
            "recorded_at": w.logged_at.isoformat(),
            "stress_level": w.stress_score,
            "fatigue_level": w.fatigue_score,
            "sleep_hours": w.sleep_hours,
            "notes": None,
        }
        for w in sorted(wellbeing, key=lambda x: x.logged_at, reverse=True)
        if w.stress_score is not None or w.fatigue_score is not None or w.sleep_hours is not None
    ][:5]

    vals_recent = [float(r.glucose_mg_dl) for r in readings[-30:]]
    personal_summary: list[str] = []
    if vals_recent:
        latest_r = round(vals_recent[-1])
        avg_r = round(sum(vals_recent) / len(vals_recent))
        tir_r = round(100.0 * sum(1 for v in vals_recent if 70 <= v <= 180) / len(vals_recent))
        highs_r = sum(1 for v in vals_recent if v >= 180)
        lows_r = sum(1 for v in vals_recent if v < 70)
        personal_summary.append(
            f"Latest reading: {latest_r} mg/dL · Recent average: {avg_r} mg/dL ({tir_r}% in 70–180 target range)."
        )
        personal_summary.append(
            f"Across your last {len(vals_recent)} readings: {highs_r} high (>=180 mg/dL) and {lows_r} low (<70 mg/dL)."
        )
    if meals:
        personal_summary.append(f"Recent logged meals: {', '.join(m.description for m in meals[:3])}.")
    if meds:
        personal_summary.append(f"Active medicines: {', '.join(m.medication_name for m in meds[:4])}.")
    if kindred_insights.get("sessions_analyzed", 0) > 0:
        personal_summary.append(kindred_insights["headline"])
        if not any("stress" in q.get("question", "").lower() or "mental" in q.get("question", "").lower() or "distress" in q.get("question", "").lower() for q in questions):
            questions.append(
                {
                    "question": "Kindred noted emotional stress or energy changes alongside my recent glucose logs — could stress, sleep, or diabetes distress be affecting my readings, and what support options do you recommend?",
                    "why": "Mental stress hormones (cortisol) and diabetes burnout can directly influence daily blood sugar and self-care energy.",
                }
            )

    payload = {
        "patient_id": str(patient.id),
        "display_name": patient.display_name,
        "personal_summary": personal_summary,
        "metrics": rhy_card,
        "medications": [f"{m.medication_name} {m.recorded_dose or ''} ({m.prescribed_schedule or ''})" for m in meds],
        "questions": questions,
        "kindred_insights": kindred_insights,
        "wellbeing_notes": wellbeing_notes,
        "exercise_summary": {
            "weekly_minutes": mover_card.get("weekly_minutes", 0),
            "target_minutes": mover_card.get("target_minutes", 150),
            "resistance_sessions": mover_card.get("resistance_sessions", 0),
            "resistance_target": mover_card.get("resistance_target", 2),
        },
        "clinician_appendix": {
            "cohort_type": patient.cohort_type,
            "source_dataset": patient.source_dataset,
            "data_used": {
                "rhythm": rhy["data_used"],
                "plate": plt["data_used"],
                "dose_diary": dose["data_used"],
                "kindred": kin["data_used"],
            },
        },
    }

    if format == "html":
        q_html = "".join(f"<li><strong>{q['question']}</strong><br/><small>Why: {q['why']}</small></li>" for q in questions)
        m_html = "".join(f"<li>{m}</li>" for m in payload["medications"])
        s_html = "".join(f"<li>{s}</li>" for s in payload["personal_summary"])
        wb_html = "".join(
            f"<li>{tk}</li>"
            for tk in (kindred_insights.get("takeaways") or [])
        ) or "<li>No wellbeing insights learned yet.</li>"
        html = f"""<!doctype html>
<html><head><meta charset="utf-8"/><title>GlyCadence Visit Report — {patient.display_name}</title>
<style>body{{font-family:Inter,system-ui,sans-serif;max-width:760px;margin:32px auto;color:#2B1E2F;line-height:1.5}}
h1{{color:#2B1E2F;border-bottom:2px solid #F2A93B;padding-bottom:8px}}ul{{padding-left:20px}}li{{margin-bottom:8px}}
.box{{background:#FBF6EF;border:1px solid #E9DCCB;border-radius:12px;padding:16px;margin:16px 0}}</style></head>
<body><h1>GlyCadence Clinician Visit Report</h1><p><strong>Patient:</strong> {patient.display_name}</p>
<div class="box"><h2>Recent Glucose &amp; Care Overview</h2><ul>{s_html}</ul></div>
<div class="box"><h2>What Kindred Learned (Emotional &amp; Physical Health Summary)</h2><ul>{wb_html}</ul></div>
<div class="box"><h2>Active Medicines</h2><ul>{m_html}</ul></div>
<div class="box"><h2>Questions for This Visit</h2><ol>{q_html}</ol></div>
<p><small>Cohort: {patient.cohort_type} | Source: {patient.source_dataset} | Non-diagnostic summary</small></p></body></html>"""
        return HTMLResponse(content=html)

    return payload


class ExerciseLogRequest(BaseModel):
    activity_type: str = Field(default="walk", max_length=64)
    duration_min: int = Field(ge=5, le=300)
    intensity: Literal["low", "moderate", "vigorous"] = "moderate"


@router.get("/exercise/plan")
def get_exercise_plan(
    patient_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from app.rag.reliability import verify_rag_recommendation
    from app.rag.retriever import retrieve_hybrid

    patient = require_patient_access(patient_id, current_user, db, write=False)
    readings, _, meds, _, _ = _load_core(db, patient.id)
    ex_key = (str(patient.id), str(readings[-1].id) if readings else "none", len(meds))
    cached_ex = _EXERCISE_CACHE.get(ex_key)
    if cached_ex and (_time.monotonic() - cached_ex[0]) < 300.0:
        return cached_ex[1]

    mover = run_mover_agent(db, patient, readings, meds)
    latest_v = readings[-1].glucose_mg_dl if readings else None
    rag_chunks = retrieve_hybrid(
        db,
        patient=patient,
        query=f"diabetes physical activity exercise safety {patient.diabetes_type}",
        categories=["exercise", "glycemic_targets"],
        top_k=3,
        include_patient_records=True,
        refresh_patient=False,
    )
    mover_text = " ".join(f["rendered_text"] for f in mover.get("findings", []))
    verification = verify_rag_recommendation(
        domain="exercise",
        text=mover_text,
        retrieved_chunks=rag_chunks,
        diabetes_type=patient.diabetes_type,
        latest_glucose_mg_dl=latest_v,
    )
    out_ex = {"patient_id": str(patient.id), "mover": mover, "verification": verification}
    _EXERCISE_CACHE[ex_key] = (_time.monotonic(), out_ex)
    return out_ex


@router.post("/exercise/log")
def log_exercise_session(
    patient_id: uuid.UUID,
    payload: ExerciseLogRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    rec = ActivityRecord(
        id=uuid.uuid4(),
        patient_id=patient.id,
        cohort_type=patient.cohort_type,
        recorded_at=datetime.now(timezone.utc),
        activity_type=payload.activity_type,
        active_minutes=payload.duration_min,
        intensity=payload.intensity,
        source_dataset="app_user",
    )
    db.add(rec)
    db.commit()
    return {"status": "logged", "id": str(rec.id)}


class DailyPulseRequest(BaseModel):
    slot: Literal["morning", "midday", "night"]
    glucose_mg_dl: float = Field(ge=25.0, le=600.0)
    meds_taken_status: Literal["taken", "delayed", "missed", "none"] = "taken"
    feeling_note: str | None = Field(default=None, max_length=500)


class AddMedicineRequest(BaseModel):
    medication_name: str = Field(min_length=2, max_length=120)
    drug_class: str = Field(default="Other", max_length=64)
    recorded_dose: str = Field(min_length=1, max_length=64)
    prescribed_schedule: str = Field(min_length=2, max_length=120)
    units_on_hand: float = Field(default=30.0, ge=0.0, le=500.0)


class WellbeingChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1500)
    mode: Literal["auto", "gemini", "deterministic_fallback"] = "auto"


@router.post("/daily-pulse")
def submit_daily_pulse(
    patient_id: uuid.UUID,
    payload: DailyPulseRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """Compulsory daily Morning / Mid-day / Night pulse: saves glucose, med timing, and how the patient felt."""
    from app.models import PatientMemory

    patient = require_patient_access(patient_id, current_user, db, write=False)
    now_utc = datetime.now(timezone.utc)

    g = GlucoseReading(
        id=uuid.uuid4(),
        patient_id=patient.id,
        cohort_type=patient.cohort_type,
        recorded_at=now_utc,
        raw_timestamp=now_utc.isoformat(),
        timestamp_semantics="utc_exact",
        timezone_basis="source_confirmed",
        glucose_mg_dl=payload.glucose_mg_dl,
        raw_value=payload.glucose_mg_dl,
        raw_unit="mg/dL",
        reading_type={"morning": "fasting", "midday": "pre_meal", "night": "bedtime"}[payload.slot],
        observation_provenance="native",
        source_dataset="app_user",
        source_record_id=f"pulse_{payload.slot}_{now_utc.date().isoformat()}",
    )
    db.add(g)

    if payload.meds_taken_status != "none":
        active_meds = list(
            db.scalars(select(Medication).where(Medication.patient_id == patient.id, Medication.is_active.is_(True))).all()
        )
        for m in active_meds[:1]:
            db.add(
                MedicationEvent(
                    id=uuid.uuid4(),
                    patient_id=patient.id,
                    cohort_type=patient.cohort_type,
                    medication_id=m.id,
                    event_time=now_utc,
                    status=payload.meds_taken_status,
                    event_source="patient_log",
                    notes=f"Daily {payload.slot} pulse",
                    source_dataset="app_user",
                )
            )

    note_clean = payload.feeling_note.strip() if payload.feeling_note and payload.feeling_note.strip() else ""
    if note_clean:
        from app.services.patient_learning import extract_and_learn_from_text

        extract_and_learn_from_text(db, patient, note_clean, source="daily_pulse")
        db.add(
            WellbeingRecord(
                id=uuid.uuid4(),
                patient_id=patient.id,
                cohort_type=patient.cohort_type,
                logged_at=now_utc,
                mood_notes=f"[{payload.slot}] {note_clean}",
                source_dataset="app_user",
            )
        )

    pulse_summary = f"Daily {payload.slot} check-in ({now_utc.date()}): sugar {round(payload.glucose_mg_dl)} mg/dL, meds {payload.meds_taken_status}"
    if note_clean:
        pulse_summary += f", note: {note_clean[:120]}"
    db.add(
        PatientMemory(
            id=uuid.uuid4(),
            patient_id=patient.id,
            cohort_type=patient.cohort_type,
            fact_type="medical_context",
            fact_text=pulse_summary,
            confidence="high",
        )
    )

    db.commit()
    return {
        "ok": True,
        "status": "saved",
        "glucose_id": str(g.id),
        "slot": payload.slot,
        "glucose_mg_dl": payload.glucose_mg_dl,
        "meds_taken_status": payload.meds_taken_status,
        "message": f"Saved {payload.slot} check-in ({payload.glucose_mg_dl} mg/dL).",
    }


@router.post("/medicines/add")
def add_patient_medicine(
    patient_id: uuid.UUID,
    payload: AddMedicineRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    med = Medication(
        id=uuid.uuid4(),
        patient_id=patient.id,
        cohort_type=patient.cohort_type,
        medication_name=payload.medication_name.strip(),
        drug_class=payload.drug_class,
        recorded_dose=payload.recorded_dose.strip(),
        prescribed_schedule=payload.prescribed_schedule.strip(),
        is_active=True,
        source_dataset="app_user",
    )
    db.add(med)
    db.flush()
    db.add(
        MedicationStock(
            id=uuid.uuid4(),
            medication_id=med.id,
            units_on_hand=payload.units_on_hand,
            daily_units=1.0,
        )
    )
    db.commit()
    return {"status": "added", "id": str(med.id)}


KINDRED_SESSION_TITLE = "__kindred_chat__"


def _get_or_create_kindred_session(db: Session, patient):
    from app.models import ChatSession

    sess = db.scalar(
        select(ChatSession)
        .where(ChatSession.patient_id == patient.id, ChatSession.title == KINDRED_SESSION_TITLE)
        .order_by(ChatSession.created_at.asc())
    )
    if sess is None:
        now = datetime.now(timezone.utc)
        sess = ChatSession(
            id=uuid.uuid4(),
            patient_id=patient.id,
            cohort_type=patient.cohort_type,
            title=KINDRED_SESSION_TITLE,
            created_at=now,
            updated_at=now,
        )
        db.add(sess)
        db.flush()
    return sess


@router.get("/wellbeing/chat/history")
def get_kindred_chat_history(
    patient_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict]:
    from app.models import ChatMessage, ChatSession

    patient = require_patient_access(patient_id, current_user, db, write=False)
    sess = db.scalar(
        select(ChatSession)
        .where(ChatSession.patient_id == patient.id, ChatSession.title == KINDRED_SESSION_TITLE)
        .order_by(ChatSession.created_at.asc())
    )
    if sess is None:
        return []
    msgs = list(
        db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == sess.id)
            .order_by(ChatMessage.created_at.asc())
        ).all()
    )
    return [
        {
            "id": str(m.id),
            "role": "user" if m.role == "patient" else "kindred",
            "text": m.content,
            "created_at": m.created_at.isoformat(),
        }
        for m in msgs
    ]


@router.delete("/wellbeing/chat/history", status_code=status.HTTP_204_NO_CONTENT)
def clear_kindred_chat_history(
    patient_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    from app.models import ChatMessage, ChatSession

    patient = require_patient_access(patient_id, current_user, db, write=False)
    sess = db.scalar(
        select(ChatSession)
        .where(ChatSession.patient_id == patient.id, ChatSession.title == KINDRED_SESSION_TITLE)
        .order_by(ChatSession.created_at.asc())
    )
    if sess is None:
        return
    msgs = list(db.scalars(select(ChatMessage).where(ChatMessage.session_id == sess.id)).all())
    for m in msgs:
        db.delete(m)
    db.commit()


def _kindred_topic_fallback(text: str, prev_count: int, *, roman_urdu: bool = False) -> str:
    low = text.lower().strip()
    if roman_urdu:
        if any(w in low for w in ("hi", "hello", "hey", "salam", "assalam", "need to talk", "baat", "karni", "sun")) and len(low) < 45:
            return (
                "Assalam-o-Alaikum! Main bilkul yahin hoon aur aap ki baat dhyan se sun rahi hoon. "
                "Aaram se jo bhi aapke dil mein hai share karein — kya chal raha hai aaj?"
            )
        if any(w in low for w in ("anxious", "anxiety", "panic", "worried", "exam", "exams", "stress", "stressed", "tension", "pareshan")):
            return (
                "Lagta hai aap par kaafi pressure aur tension hai, aur aise waqt mein bechaini hona bilkul natural hai. "
                "Abhi 1 minute ke liye gehri saans lein (4 seconds andar, 6 seconds bahar) taake zehen thoda halka ho. "
                "Sab se zyada kis baat ki tension ho rahi hai is waqt?"
            )
        if any(w in low for w in ("sad", "cry", "crying", "depress", "udaas", "rona", "hurt", "empty", "akela", "lonely")):
            return (
                "Mujhe afsos hai ke aap is waqt udaas ya heavy feel kar rahi hain. "
                "Aap ko akele yeh sab bardasht karne ki zaroorat nahi hai — main aap ke saath hoon. "
                "Kya aaj koi khaas baat hui ya kaafi din se dil bhaari hai?"
            )
        if any(w in low for w in ("sleep", "insomnia", "neend", "tired", "thak", "exhaust", "fatigue", "burnout")):
            return (
                "Jab neend poori na ho ya thakaan zyada ho toh har cheez aur mushkil lagti hai. "
                "Aap ko apni sehat aur aaram ka poora haq hai. "
                "Kya raat ko neend aane mein mushkil ho rahi hai ya din bhar energy low rehti hai?"
            )
        return (
            "Shukriya ke aap ne apni feeling mujh se share ki. "
            "Jo bhi aap mehsoos kar rahi hain woh bilkul valid hai — aaram se aur batayein, main sun rahi hoon."
        )
    if any(w in low for w in ("hi", "hello", "hey", "salam", "assalam", "need to talk", "can we talk", "are you there")) and len(low) < 45:
        return (
            "I'm right here with you, and I'm listening. Take your time — you don't have to organize your thoughts perfectly. "
            "What's on your mind right now?"
        )
    if any(w in low for w in ("anxious", "anxiety", "panic", "worried", "worry", "scared", "nervous", "overthinking", "exam", "exams", "stress", "stressed")):
        return (
            "It sounds like your mind is carrying a lot of pressure right now, and feeling anxious or wound up in that spot makes complete sense. "
            "Try dropping your shoulders and doing one slow exhale longer than your inhale (in for 4, out for 6) just to give your body a small pause. "
            "What specific part of this feels most overwhelming at the moment?"
        )
    if any(w in low for w in ("sad", "cry", "crying", "depress", "hopeless", "down", "hurt", "heartbreak", "empty", "miserable")):
        return (
            "I'm really sorry you're hurting right now. You don't have to pretend to be okay or rush past how heavy this feels. "
            "If you feel up to sharing, did something happen today that brought this on, or has it been building up quietly for a while?"
        )
    if any(w in low for w in ("sleep", "insomnia", "tired", "exhaust", "fatigue", "drained", "burnout", "burned out", "burnt out")):
        return (
            "Being deeply tired or running on poor sleep makes everything else feel ten times harder to carry. "
            "You deserve real rest, not just pushing through on empty. "
            "Have you been having trouble falling asleep, waking up in the night, or just feeling mentally drained even when you do rest?"
        )
    if any(w in low for w in ("lonely", "alone", "nobody", "no one", "family", "parents", "friend", "friends", "fight", "argued")):
        return (
            "Feeling unsupported or disconnected from the people around you can hurt deeply. "
            "I'm glad you came here instead of holding it all inside. "
            "Do you want to vent about what happened, or would it help to talk through how you'd like to handle it?"
        )
    if any(w in low for w in ("angry", "mad", "frustrated", "annoyed", "irritated", "fed up", "sick of")):
        return (
            "That frustration makes total sense — it's exhausting when things keep piling up or not going the way they should. "
            "You have every right to vent about it here without being judged. "
            "What triggered it most today?"
        )
    if any(w in low for w in ("dizzy", "pain", "headache", "tingl", "numb", "blur", "sick", "nausea", "fever")):
        return (
            "Thank you for letting me know about how your body is feeling — physical symptoms can be scary and draining on top of everything else. "
            "I've saved this note for your doctor visit report; please sit somewhere comfortable, sip water, and reach out to your doctor if symptoms worsen. "
            "When did you first start noticing this?"
        )
    if prev_count >= 2:
        return (
            f"Thank you for sharing more about that — it makes sense why \"{text[:70]}\" is weighing on you. "
            "Take it one small step at a time rather than trying to solve everything tonight. "
            "What would feel like even a tiny relief for you over the next hour?"
        )
    return (
        "Thank you for opening up and trusting me with how you're feeling. "
        "Whatever you're carrying right now matters, and you don't have to brush it off. "
        "Tell me a little more about what's been going on — I'm here to listen."
    )


@router.post("/wellbeing/chat")
def talk_to_kindred(
    patient_id: uuid.UUID,
    payload: WellbeingChatRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """Empathetic Kindred LLM companion for physical & mental wellbeing, persisting full chat history & memory."""
    from app.agents.llm import _is_gemini_key_usable, synthesize_plain_text
    from app.core.config import get_settings
    from app.models import ChatMessage, PatientMemory

    patient = require_patient_access(patient_id, current_user, db, write=False)
    latest_rec = db.scalar(
        select(GlucoseReading)
        .where(GlucoseReading.patient_id == patient.id)
        .order_by(GlucoseReading.recorded_at.desc())
        .limit(1)
    )
    latest_g = latest_rec.glucose_mg_dl if latest_rec else None
    text = payload.message.strip()

    # Load persistent Kindred session & recent conversation turns
    k_sess = _get_or_create_kindred_session(db, patient)
    prev_msgs = list(
        db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == k_sess.id)
            .order_by(ChatMessage.created_at.desc())
            .limit(8)
        ).all()
    )
    prev_msgs.reverse()
    convo_block = (
        "\n".join(f"{'User' if m.role == 'patient' else 'Kindred'}: {m.content[:260]}" for m in prev_msgs)
        or "none yet (start of conversation)"
    )

    # Learn structured emotional themes, habits, food preferences & symptoms from every message
    from app.services.patient_learning import build_learned_patient_profile, extract_and_learn_from_text

    now_utc = datetime.now(timezone.utc)
    is_unwell = any(w in text.lower() for w in ("tingl", "numb", "blur", "dizzy", "sick", "pain", "exhaust", "vomit", "fever"))
    extract_and_learn_from_text(db, patient, text, source="kindred")
    learned_profile = build_learned_patient_profile(db, patient)
    db.add(
        WellbeingRecord(
            id=uuid.uuid4(),
            patient_id=patient.id,
            cohort_type=patient.cohort_type,
            logged_at=now_utc,
            illness_flag=is_unwell,
            mood_notes=text[:400],
            source_dataset="app_user",
        )
    )
    u_msg = ChatMessage(
        id=uuid.uuid4(),
        session_id=k_sess.id,
        role="patient",
        content=text,
        intents=["wellbeing"],
        cards=[],
        safety_passed=None,
        created_at=now_utc,
    )
    db.add(u_msg)
    db.flush()

    from app.rag.reliability import verify_rag_recommendation
    from app.rag.retriever import retrieve_hybrid

    rag_chunks = retrieve_hybrid(
        db,
        patient=patient,
        query=f"diabetes mental wellbeing stress sleep symptoms {text}",
        categories=["wellbeing", "glycemic_targets"],
        top_k=3,
        include_patient_records=True,
        refresh_patient=False,
    )

    prefs_k = db.scalar(select(PatientPreferences).where(PatientPreferences.patient_id == patient.id))
    roman_urdu = bool(prefs_k and (prefs_k.language or "en") == "roman_urdu")

    settings = get_settings()
    reply = ""
    mode = "deterministic_fallback"
    if payload.mode != "deterministic_fallback" and _is_gemini_key_usable(settings.gemini_api_key):
        lang_rule = (
            "- LANGUAGE: The user turned ON Roman Urdu mode. Write your ENTIRE reply in warm, natural Pakistani Roman Urdu using ONLY English/Latin alphabets (e.g., 'Main samajh sakti hoon aap kitna pressure feel kar rahi hain...'). Do NOT use Urdu Arabic script.\n"
            if roman_urdu
            else ""
        )
        prompt = (
            f"You are Kindred, a warm, deeply empathetic mental health & emotional wellbeing companion talking with {patient.display_name}.\n"
            "IMPORTANT:\n"
            f"{lang_rule}"
            "- Listen first to what they ACTUALLY just said and continue the conversation naturally from the history & learned memory below so they feel genuinely known and remembered.\n"
            "- Do NOT repeat the same canned line or keep bringing up 'diabetes' or lecturing about blood sugar unless they specifically mention diabetes or a physical symptom.\n"
            f"- Background context (only mention gently if directly relevant): latest glucose {round(latest_g) if latest_g else 'unknown'} mg/dL.\n\n"
            f"What you have learned & remembered about {patient.display_name}:\n{learned_profile['prompt_block']}\n\n"
            f"Conversation so far:\n{convo_block}\n\n"
            f"User just said: {text}\n\n"
            "Respond naturally in 3-4 genuine, caring, human sentences: directly address what they just said, validate their exact feeling, offer 1 gentle supportive thought or coping step tailored to their situation, and ask 1 warm follow-up question."
        )
        ok, g_txt, _ = synthesize_plain_text(
            prompt,
            api_key=settings.gemini_api_key or "",
            model=settings.gemini_model,
            temperature=0.5,
            max_output_tokens=220,
        )
        if ok and g_txt:
            reply = g_txt
            mode = "gemini"

    if not reply:
        reply = _kindred_topic_fallback(text, len(prev_msgs), roman_urdu=roman_urdu)

    k_msg = ChatMessage(
        id=uuid.uuid4(),
        session_id=k_sess.id,
        role="cadie",
        content=reply,
        intents=["wellbeing"],
        cards=[],
        safety_passed=True,
        created_at=datetime.now(timezone.utc),
    )
    db.add(k_msg)
    k_sess.updated_at = k_msg.created_at
    db.commit()

    verification = verify_rag_recommendation(
        domain="wellbeing",
        text=reply,
        retrieved_chunks=rag_chunks,
        diabetes_type=patient.diabetes_type,
        latest_glucose_mg_dl=latest_g,
    )

    return {
        "reply": reply,
        "execution_mode": mode,
        "saved_to_memory": True,
        "flagged_for_doctor": is_unwell,
        "verification": verification,
    }
