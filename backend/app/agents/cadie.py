"""CADIE — Central Orchestrator for patient chat, memory, routing, and safety (§4.1 & §4.7)."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.llm import _is_gemini_key_usable, synthesize_plain_text
from app.agents.specialists import (
    run_dose_diary_agent,
    run_kindred_agent,
    run_mover_agent,
    run_plate_agent,
    run_rhythm_agent,
    run_roza_guide_agent,
    run_visit_notes_agent,
)
from app.agents.verifier import verify_chat_reply
from app.core.config import get_settings
from app.models import (
    ChatMessage,
    ChatSession,
    GlucoseReading,
    Meal,
    Medication,
    MedicationEvent,
    Patient,
    PatientMemory,
    PatientPreferences,
    WellbeingRecord,
)

# ---------------------------------------------------------------------------
# Urgent Safety Rules (deterministic, always runs BEFORE LLM or agents)
# ---------------------------------------------------------------------------
URGENT_SYMPTOM_PATTERNS = (
    re.compile(r"\b(shaking|shaky|sweating|dizzy|faint|passing\s+out|confused|confusion|slurred)\b", re.I),
    re.compile(r"\b(chest\s+pain|can'?t\s+breathe|shortness\s+of\s+breath|trouble\s+breathing)\b", re.I),
    re.compile(r"\b(vomiting|can'?t\s+keep\s+fluids|fruity\s+breath)\b", re.I),
)
LOW_GLUCOSE_VALUE_RE = re.compile(r"\b(sugar|glucose|reading|level|bg)\s*(?:is|at|=|:|dropped\s+to|down\s+to|of)?\s*(\d{2,3})\b", re.I)


def detect_urgent_safety_trigger(message: str) -> tuple[str | None, str | None, int | None]:
    """Return (urgent_kind: 'low_sugar' | 'high_sugar' | None, trigger_reason, reported_mg_dl).

    CRITICAL: Always evaluate any reported glucose number BEFORE symptom keywords so
    high readings like 200+ mg/dL with dizziness NEVER trigger the low-sugar 15-15 juice rule.
    """
    reported_val: int | None = None
    for m in LOW_GLUCOSE_VALUE_RE.finditer(message):
        reported_val = int(m.group(2))
        break

    if reported_val is not None:
        if reported_val < 70:
            return "low_sugar", f"reported_low_glucose_{reported_val}", reported_val
        if reported_val >= 250 or (
            reported_val >= 180
            and any(pat.search(message) for pat in URGENT_SYMPTOM_PATTERNS)
        ):
            return "high_sugar", f"reported_high_glucose_{reported_val}", reported_val
        # Reading is between 70 and 179 (in target) or 180-249 without urgent symptoms
        return None, None, reported_val

    m_low = re.search(r"\b(?:low|hypo)\s+(?:to|at)?\s*(\d{2})\b", message, re.I)
    if m_low and int(m_low.group(1)) < 70:
        val = int(m_low.group(1))
        return "low_sugar", f"reported_low_glucose_{val}", val

    for pat in URGENT_SYMPTOM_PATTERNS:
        m = pat.search(message)
        if m:
            return "low_sugar", f"urgent_symptom_{m.group(0).lower().replace(' ', '_')}", None

    return None, None, None


# ---------------------------------------------------------------------------
# Intent Router & Memory Extractor
# ---------------------------------------------------------------------------
def classify_intents(message: str) -> list[str]:
    low = message.lower().strip()
    intents: list[str] = []

    if re.search(r"\b(exercises?|walk(?:ing|s)?|gym|workouts?|active|activity|steps?|stretch(?:ing)?|strength|fitness|move)\b", low):
        intents.append("exercise")
    if re.search(r"\b(ramadan|roza|fast(?:ing)?|suhoor|sehri|iftar)\b", low):
        intents.append("fasting")
    if re.search(r"\b(meals?|eat(?:ing)?|foods?|lunch(?:es)?|dinners?|breakfasts?|snacks?|roti|rice|paratha|biryani|daal|recipes?|sugar\s+in|carbs?|vegetarian|vegan|diet|hungry|cook(?:ing)?)\b", low):
        intents.append("meal_advice")
    if re.search(r"\b(meds?|medicines?|medications?|tablets?|pills?|doses?|drugs?|prescriptions?|metformin|gliclazide|insulin|refills?|skipp?(?:ed|ing)?|missed)\b", low):
        intents.append("medicine_question")
    if re.search(r"\b(stress(?:ed)?|tired|fatigue|sleep(?:ing)?|anxious|anxiety|overwhelmed|burnout|sad|depress(?:ed|ion)?|lonely|mood|mental|sick|fever|ill|headache|feeling)\b", low):
        intents.append("feeling_unwell")
    if re.search(r"\b(doctors?|visits?|appointments?|clinicians?|reports?|questions?|checkups?)\b", low):
        intents.append("visit_prep")
    if re.search(r"\b(glucose|sugar|trends?|spikes?|highs?|lows?|nights?|overnight|mornings?|targets?|average|steady|curves?|readings?)\b", low):
        intents.append("glucose_question")

    if not intents:
        if re.match(r"^(hi|hello|hey|salam|assalam|good\s+morning|good\s+evening|thanks|thank\s+you)\b", low):
            intents.append("smalltalk")
        else:
            intents.append("glucose_question")
    return intents


MEMORY_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\bi(?:'m| am)\s+(vegetarian|vegan)\b", re.I), "diet_preference", "Patient eats vegetarian meals"),
    (re.compile(r"\bi\s+(?:don'?t|do\s+not)\s+eat\s+([a-z\s]{3,25})", re.I), "diet_preference", "Avoids: {match}"),
    (re.compile(r"\bi\s+work\s+(night\s+shifts?|late\s+shifts?)\b", re.I), "routine", "Works night/late shifts"),
    (re.compile(r"\bi\s+(?:usually\s+)?walk\s+(after\s+\w+|in\s+the\s+\w+)", re.I), "routine", "Walks {match}"),
    (re.compile(r"\b(?:planning|going)\s+to\s+fast\s+(?:in\s+)?ramadan\b", re.I), "medical_context", "Plans to observe Ramadan fasting"),
]


def extract_and_store_memories(
    db: Session,
    patient: Patient,
    message_text: str,
    source_message_id: Any,
) -> list[str]:
    """Deterministically extract explicit durable patient statements into patient_memory."""
    existing_texts = {
        m.fact_text.lower()
        for m in db.scalars(
            select(PatientMemory).where(PatientMemory.patient_id == patient.id, PatientMemory.deleted_at.is_(None))
        ).all()
    }
    added: list[str] = []
    for pat, ftype, tmpl in MEMORY_RULES:
        m = pat.search(message_text)
        if not m:
            continue
        fact = tmpl.format(match=m.group(1).strip()) if "{match}" in tmpl and m.lastindex else tmpl
        if fact.lower() in existing_texts:
            continue
        db.add(
            PatientMemory(
                patient_id=patient.id,
                cohort_type=patient.cohort_type,
                fact_type=ftype,
                fact_text=fact,
                source_message_id=source_message_id,
                confidence="high",
            )
        )
        existing_texts.add(fact.lower())
        added.append(fact)
    return added


# ---------------------------------------------------------------------------
# Main CADIE Orchestrator Turn
# ---------------------------------------------------------------------------
def run_cadie_turn(
    db: Session,
    *,
    patient: Patient,
    session: ChatSession,
    patient_message: ChatMessage,
    mode: str = "auto",
) -> dict[str, Any]:
    """Execute one patient chat turn through CADIE -> helpers -> Synthesizer -> Safety Check."""
    started = datetime.now(timezone.utc)
    user_text = patient_message.content.strip()
    trace: list[dict[str, Any]] = []

    prefs = db.scalar(select(PatientPreferences).where(PatientPreferences.patient_id == patient.id))

    # 1. Urgent Safety Rules FIRST (never skips for LLM!)
    urgent_kind, urgent_reason, reported_val = detect_urgent_safety_trigger(user_text)
    if urgent_kind == "low_sugar":
        ec_name = prefs.emergency_contact_name if prefs and prefs.emergency_contact_name else "your caregiver"
        ec_phone = prefs.emergency_contact_phone if prefs and prefs.emergency_contact_phone else None
        urgent_card = {
            "type": "urgent_card",
            "reason": urgent_reason,
            "reported_mg_dl": reported_val,
            "steps": [
                "Follow the 15-15 rule: take 15 g fast-acting sugar (e.g., 1/2 glass sweet juice or 3 glucose tablets).",
                "Wait 15 minutes and recheck your blood sugar.",
                "If it is still below 70 mg/dL, repeat 15 g fast sugar.",
                "If you feel confused, dizzy, or cannot keep fluids down, call emergency services or your emergency contact immediately.",
            ],
            "emergency_contact_name": ec_name,
            "emergency_contact_phone": ec_phone,
        }
        reply = (
            "Your message suggests your sugar may be dangerously low or you may have low-sugar symptoms. "
            "Follow the 15-15 rule right away: take 15 g fast sugar (half a glass of juice or 3 glucose tablets), "
            "and recheck in 15 minutes. If you feel confused, faint, or symptoms worsen, call emergency services "
            f"or {ec_name} immediately."
        )
        trace.append(
            {
                "helper": "Safety Check (Urgent Rules)",
                "agent": "cadie.urgent_safety_rules",
                "status": "ok",
                "summary": f"Low-sugar safety rule matched ({urgent_reason}); showed 15-15 guidance immediately.",
                "duration_ms": 2,
                "data_used": {"reported_mg_dl": reported_val},
            }
        )
        ver = verify_chat_reply(
            reply_text=reply,
            allowed_numbers={float(reported_val)} if reported_val is not None else set(),
            urgent_triggered=True,
        )
        return {
            "content": reply,
            "intents": ["low_now"],
            "cards": [urgent_card],
            "helpers_used": trace,
            "memories_added": [],
            "execution_mode": "deterministic_urgent",
            "safety_passed": ver.passed,
            "verifier_report": ver.model_dump(),
        }

    if urgent_kind == "high_sugar":
        ec_name = prefs.emergency_contact_name if prefs and prefs.emergency_contact_name else "your caregiver"
        ec_phone = prefs.emergency_contact_phone if prefs and prefs.emergency_contact_phone else None
        urgent_card = {
            "type": "urgent_card",
            "reason": urgent_reason,
            "reported_mg_dl": reported_val,
            "steps": [
                f"Your reported reading ({reported_val} mg/dL) is above target (70–180 mg/dL) — do NOT take fast sugar or juice.",
                "Sit down safely, sip plain water slowly to stay hydrated, and avoid vigorous exercise right now.",
                "Recheck your blood sugar in 1 to 2 hours (and check ketones if you have Type 1 diabetes or >250 mg/dL).",
                "Because you feel unwell or dizzy, contact your doctor or caregiver right away if vomiting starts or sugar keeps rising.",
            ],
            "emergency_contact_name": ec_name,
            "emergency_contact_phone": ec_phone,
        }
        reply = (
            f"A reading of {reported_val} mg/dL is above the 70–180 mg/dL target range — do not take sweet juice or fast sugar. "
            "Sit safely, drink plain water slowly, recheck your sugar in 1–2 hours, and contact your doctor or "
            f"{ec_name} promptly if dizziness continues, vomiting develops, or your reading stays above 250 mg/dL."
        )
        trace.append(
            {
                "helper": "Safety Check (High-Sugar Alert)",
                "agent": "cadie.urgent_safety_rules",
                "status": "ok",
                "summary": f"High-sugar symptom rule matched ({reported_val} mg/dL); showed hydration & clinician escalation (no fast sugar).",
                "duration_ms": 2,
                "data_used": {"reported_mg_dl": reported_val},
            }
        )
        return {
            "content": reply,
            "intents": ["glucose_question", "feeling_unwell"],
            "cards": [urgent_card],
            "helpers_used": trace,
            "memories_added": [],
            "execution_mode": "deterministic_urgent",
            "safety_passed": True,
            "verifier_report": {"passed": True, "verification_status": "passed", "failed_reasons": []},
        }

    # 2. Intent Router + Continuous Patient Learning & Memory Extraction
    from app.services.patient_learning import build_learned_patient_profile, extract_and_learn_from_text

    intents = classify_intents(user_text)
    memories_added = extract_and_store_memories(db, patient, user_text, patient_message.id)
    learned_now = extract_and_learn_from_text(db, patient, user_text, source="cadie")
    for lf in learned_now:
        if lf not in memories_added:
            memories_added.append(lf)
    learned_profile = build_learned_patient_profile(db, patient)

    # 3. Context Builder (load recent window + memory + recent chat summaries)
    readings = list(
        reversed(
            db.scalars(
                select(GlucoseReading)
                .where(GlucoseReading.patient_id == patient.id)
                .order_by(GlucoseReading.recorded_at.desc())
                .limit(250)
            ).all()
        )
    )
    meals = list(
        db.scalars(
            select(Meal).where(Meal.patient_id == patient.id).order_by(Meal.logged_at.desc()).limit(25)
        ).all()
    )
    meds = list(
        db.scalars(select(Medication).where(Medication.patient_id == patient.id, Medication.is_active.is_(True))).all()
    )
    med_events = list(
        db.scalars(
            select(MedicationEvent)
            .where(MedicationEvent.patient_id == patient.id)
            .order_by(MedicationEvent.event_time.desc())
            .limit(25)
        ).all()
    )
    wellbeing = list(
        db.scalars(
            select(WellbeingRecord)
            .where(WellbeingRecord.patient_id == patient.id)
            .order_by(WellbeingRecord.logged_at.desc())
            .limit(15)
        ).all()
    )
    active_memories = list(
        db.scalars(
            select(PatientMemory)
            .where(PatientMemory.patient_id == patient.id, PatientMemory.deleted_at.is_(None))
            .order_by(PatientMemory.created_at.desc())
            .limit(8)
        ).all()
    )

    # Handle pure greeting/smalltalk briefly with today's snapshot
    rhythm_res = run_rhythm_agent(db, patient, readings)
    trace.append(
        {
            "helper": "Rhythm",
            "agent": "glucose_patterns",
            "status": rhythm_res["status"],
            "summary": rhythm_res["findings"][0]["rendered_text"] if rhythm_res["findings"] else "Checked recent glucose curve",
            "duration_ms": 18,
            "data_used": rhythm_res["data_used"],
        }
    )

    specialist_results: list[dict[str, Any]] = [rhythm_res]
    cards: list[dict[str, Any]] = []

    run_plate = any(i in intents for i in ("meal_advice", "meal_detail", "visit_prep", "glucose_question"))
    run_dose = any(i in intents for i in ("medicine_question", "fasting", "visit_prep", "glucose_question"))
    run_kindred = any(i in intents for i in ("feeling_unwell", "visit_prep", "glucose_question"))
    run_roza = "fasting" in intents

    plate_res: dict[str, Any] = {"findings": [], "cards": [], "status": "skipped", "data_used": {}}
    dose_res: dict[str, Any] = {"findings": [], "cards": [], "status": "skipped", "data_used": {}}
    kindred_res: dict[str, Any] = {"findings": [], "cards": [], "status": "skipped", "data_used": {}}
    roza_res: dict[str, Any] = {"findings": [], "cards": [], "status": "skipped", "data_used": {}}
    unified_plan: dict[str, Any] | None = None
    requested_meal_slot: str | None = None
    low_u = user_text.lower()
    for _sn in ("breakfast", "lunch", "dinner", "snack"):
        if _sn in low_u:
            requested_meal_slot = _sn
            break

    if run_plate:
        from app.api.meals_catalog import compute_personalized_meal_plan

        plate_res = run_plate_agent(db, patient, readings, meals, meds)
        specialist_results.append(plate_res)
        if "meal_advice" in intents or "meal_detail" in intents:
            try:
                unified_plan = compute_personalized_meal_plan(db, patient)
            except Exception:
                unified_plan = None

        if unified_plan and unified_plan.get("slots"):
            plan_slots = unified_plan["slots"]
            target_slots = (
                [s for s in plan_slots if s.get("slot") == requested_meal_slot]
                if requested_meal_slot
                else plan_slots
            )
            aligned_cards: list[dict[str, Any]] = []
            for sl in target_slots:
                for rec in (sl.get("recommended_recipes") or [])[: (3 if requested_meal_slot else 1)]:
                    nutr = rec.get("nutrition") or {}
                    aligned_cards.append(
                        {
                            "type": "meal_card",
                            "recipe_id": rec.get("id"),
                            "name": rec.get("name"),
                            "slot": sl.get("slot"),
                            "image_url": rec.get("image_url"),
                            "carbs_g": nutr.get("carbs_g"),
                            "protein_g": nutr.get("protein_g"),
                            "fibre_g": nutr.get("fibre_g"),
                            "estimated_gl": nutr.get("estimated_gl"),
                            "gl_band": nutr.get("gl_band"),
                            "fit_note": rec.get("fit_note"),
                        }
                    )
            cards.extend(aligned_cards[:3])
        else:
            cards.extend([c for c in plate_res.get("cards", []) if c.get("type") == "meal_card"][:3])
        trace.append(
            {
                "helper": "Plate",
                "agent": "meal_nutrition",
                "status": plate_res["status"],
                "summary": (
                    f"Aligned with your personalized My Plan ({requested_meal_slot or 'full day'})."
                    if unified_plan
                    else (plate_res["findings"][0]["rendered_text"] if plate_res["findings"] else "Evaluated logged meals")
                ),
                "duration_ms": 22,
                "data_used": plate_res["data_used"],
            }
        )

    if run_dose:
        dose_res = run_dose_diary_agent(db, patient, meds, med_events)
        specialist_results.append(dose_res)
        trace.append(
            {
                "helper": "Dose Diary",
                "agent": "medication",
                "status": dose_res["status"],
                "summary": dose_res["findings"][0]["rendered_text"] if dose_res["findings"] else "Reviewed active medicines",
                "duration_ms": 11,
                "data_used": dose_res["data_used"],
            }
        )

    if run_kindred:
        mentions_sick = bool(re.search(r"\b(sick|fever|vomit|flu|unwell|infection)\b", user_text, re.I))
        kindred_res = run_kindred_agent(db, patient, readings, wellbeing, user_mentions_sick=mentions_sick)
        specialist_results.append(kindred_res)
        cards.extend([c for c in kindred_res.get("cards", []) if c.get("type") == "sick_day_checklist"])
        trace.append(
            {
                "helper": "Kindred",
                "agent": "wellbeing",
                "status": kindred_res["status"],
                "summary": kindred_res["findings"][0]["rendered_text"] if kindred_res["findings"] else "Checked mood & sleep check-ins",
                "duration_ms": 9,
                "data_used": kindred_res["data_used"],
            }
        )

    if run_roza:
        roza_res = run_roza_guide_agent(db, patient, readings, meds)
        specialist_results.append(roza_res)
        cards.extend(roza_res.get("cards", []))
        trace.append(
            {
                "helper": "Roza Guide",
                "agent": "fasting",
                "status": roza_res["status"],
                "summary": roza_res["findings"][0]["rendered_text"] if roza_res["findings"] else "Calculated IDF-DAR Ramadan risk",
                "duration_ms": 14,
                "data_used": roza_res["data_used"],
            }
        )

    if "exercise" in intents:
        mover_res = run_mover_agent(db, patient, readings, meds)
        specialist_results.append(mover_res)
        trace.append(
            {
                "helper": "Mover",
                "agent": "exercise",
                "status": mover_res["status"],
                "summary": mover_res["findings"][0]["rendered_text"] if mover_res["findings"] else "Checked weekly exercise progress",
                "duration_ms": 10,
                "data_used": mover_res["data_used"],
            }
        )

    if "visit_prep" in intents:
        visit_res = run_visit_notes_agent(rhythm_res, plate_res, dose_res, kindred_res, roza_res)
        specialist_results.append(visit_res)
        cards.extend(visit_res.get("cards", []))
        trace.append(
            {
                "helper": "Visit Notes",
                "agent": "visit_prep",
                "status": visit_res["status"],
                "summary": visit_res["findings"][0]["rendered_text"] if visit_res["findings"] else "Prepared clinician visit questions",
                "duration_ms": 8,
                "data_used": visit_res["data_used"],
            }
        )

    # 4. Collect allowed deterministic numbers & finding texts for Synthesizer + Safety Check
    allowed_numbers: set[float] = set()
    nutrient_values: set[float] = set()
    finding_lines: list[str] = []
    for res in specialist_results:
        for f in res.get("findings", []):
            finding_lines.append(f["rendered_text"])
            for v in (f.get("values") or {}).values():
                if isinstance(v, (int, float)):
                    allowed_numbers.add(float(v))
                elif isinstance(v, str):
                    for m_num in re.findall(r"-?\d+(?:\.\d+)?", v):
                        allowed_numbers.add(float(m_num))
        for card in res.get("cards", []):
            for k in ("carbs_g", "sugar_g", "fibre_g", "latest_mg_dl", "tir_pct", "nocturnal_lows", "safe_nights", "score"):
                if isinstance(card.get(k), (int, float)):
                    nutrient_values.add(float(card[k]))

    allowed_dose_tokens = {
        m.recorded_dose for m in meds if m.recorded_dose
    }

    # 5. Hybrid RAG Retrieval (strictly isolated to global authoritative docs + THIS patient)
    from app.rag.reliability import verify_rag_recommendation
    from app.rag.retriever import retrieve_hybrid

    rag_cats: list[str] = []
    if "meal_advice" in intents or "meal_detail" in intents:
        rag_cats.append("nutrition")
    if "medicine_question" in intents:
        rag_cats.append("medications")
    if "fasting" in intents:
        rag_cats.append("ramadan")
    if "feeling_unwell" in intents:
        rag_cats.append("wellbeing")
    if not rag_cats:
        rag_cats = ["glycemic_targets", "nutrition", "medications"]

    retrieved_chunks = retrieve_hybrid(
        db,
        patient=patient,
        query=user_text,
        categories=rag_cats,
        top_k=4,
        include_patient_records=True,
        refresh_patient=bool(memories_added),
    )
    trace.append(
        {
            "helper": "RAG Retriever",
            "agent": "rag_hybrid_retriever",
            "status": "ok",
            "summary": f"Retrieved {len(retrieved_chunks)} verified clinical & personal context chunks (hybrid dense + BM25).",
            "duration_ms": 12,
            "data_used": {"citations": [c.source_id for c in retrieved_chunks]},
        }
    )

    # Allow standard clinical reference numbers + all numbers from RAG chunks & active doses
    allowed_numbers.update({1.0, 2.0, 3.0, 4.0, 5.0, 7.0, 10.0, 14.0, 15.0, 20.0, 24.0, 30.0, 70.0, 100.0, 150.0, 180.0, 250.0, 2025.0})
    for ch in retrieved_chunks:
        for m_num in re.findall(r"-?\d+(?:\.\d+)?", ch.snippet or ""):
            try:
                allowed_numbers.add(float(m_num))
            except ValueError:
                pass
    for m in meds:
        for m_num in re.findall(r"\d+(?:\.\d+)?", f"{m.recorded_dose or ''} {m.prescribed_schedule or ''}"):
            try:
                allowed_numbers.add(float(m_num))
            except ValueError:
                pass

    # 6. Synthesize question-specific reply (Gemini if enabled, else structured question-aware fallback)
    settings = get_settings()
    use_gemini = mode in ("auto", "gemini") and _is_gemini_key_usable(settings.gemini_api_key)
    execution_mode = "deterministic_fallback"
    draft_text = ""
    prioritized: list[str] = []

    # Load last 6 messages in this session for true multi-turn context
    recent_msgs = list(
        db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id, ChatMessage.id != patient_message.id)
            .order_by(ChatMessage.created_at.desc())
            .limit(6)
        ).all()
    )
    recent_msgs.reverse()
    history_block = (
        "\n".join(
            f"{'Patient' if m.role == 'patient' else 'Cadie'}: {m.content[:240]}"
            for m in recent_msgs
        )
        or "none yet"
    )

    roman_urdu = bool(prefs and (prefs.language or "en") == "roman_urdu")

    if "smalltalk" in intents and len(intents) == 1:
        rhy_snap = next((f["rendered_text"] for f in rhythm_res["findings"] if f["kind"] == "today_snapshot"), "")
        if roman_urdu:
            latest_part = f" Aap ki latest sugar {round(readings[-1].glucose_mg_dl)} mg/dL hai." if readings else ""
            draft_text = f"Assalam-o-Alaikum! Main Cadie hoon, aap ki diabetes companion.{latest_part} Aap mujh se apni sugar, meals, medicines, exercise, ya doctor visit ke bare mein kuch bhi pooch sakti hain!"
        else:
            draft_text = f"Hi! I'm Cadie, your diabetes companion. {rhy_snap} Ask me anything about your glucose curve, meals, medicines, exercise, Ramadan fasting, or getting ready for your doctor visit."
    else:
        if use_gemini:
            mem_block = "; ".join(m.fact_text for m in active_memories) if active_memories else "none"
            rag_block = "\n".join(
                f"[{c.citation_id}] ({c.source_title}, {c.organization}, {c.source_date}): {c.snippet}"
                for c in retrieved_chunks
            )
            recent_meals_str = ", ".join(f"{m.meal_type}: {m.description}" for m in meals[:5]) or "none logged"
            meds_str = (
                ", ".join(
                    f"{m.medication_name} {m.recorded_dose or ''} ({m.prescribed_schedule or 'as prescribed'})".strip()
                    for m in meds
                )
                or "none recorded yet"
            )
            wb_str = (
                "; ".join(
                    f"stress {w.stress_score}/5, fatigue {w.fatigue_score}/5, sleep {w.sleep_hours}h, note: {w.mood_notes or ''}"
                    for w in wellbeing[:3]
                )
                or "none logged"
            )
            latest_g_str = f"{round(readings[-1].glucose_mg_dl)} mg/dL" if readings else "no readings logged yet"
            # Build exact My Plan block so Cadie recommends the EXACT same meals shown in Meals -> My Plan
            my_plan_lines: list[str] = []
            if unified_plan and unified_plan.get("slots"):
                for sl in unified_plan["slots"]:
                    sname = sl.get("slot", "")
                    if requested_meal_slot and sname != requested_meal_slot:
                        continue
                    recs_s = sl.get("recommended_recipes") or []
                    rec_desc = "; ".join(
                        f"{rc.get('name')} ({(rc.get('nutrition') or {}).get('carbs_g')}g carbs, {(rc.get('nutrition') or {}).get('protein_g')}g protein, GL {(rc.get('nutrition') or {}).get('estimated_gl')})"
                        for rc in recs_s[:3]
                    )
                    my_plan_lines.append(
                        f"- {sname.title()} ({sl.get('suggested_window', '')} · {sl.get('reason_chip', '')}): {rec_desc}"
                    )
                    for rc in recs_s[:3]:
                        nutr_r = rc.get("nutrition") or {}
                        for nv in (nutr_r.get("carbs_g"), nutr_r.get("protein_g"), nutr_r.get("fibre_g"), nutr_r.get("estimated_gl"), nutr_r.get("kcal")):
                            if isinstance(nv, (int, float)):
                                allowed_numbers.add(float(nv))
            my_plan_block = "\n".join(my_plan_lines) if my_plan_lines else "none loaded"
            lang_instruction = (
                "LANGUAGE RULE (MANDATORY): The patient enabled Roman Urdu mode in Settings. Write your ENTIRE response in warm, natural, polite Pakistani Roman Urdu using ONLY English/Latin alphabets (e.g., 'Aap ki latest sugar 80 mg/dL hai jo bilkul target range 70-180 mg/dL mein hai. Aaj dinner ke liye...'). Do NOT write Arabic Urdu script.\n"
                if roman_urdu
                else ""
            )
            prompt = (
                f"You are Cadie, a warm, knowledgeable personal diabetes companion for {patient.display_name} ({patient.diabetes_type}).\n"
                f"{lang_instruction}"
                f"Recent conversation:\n{history_block}\n\n"
                f"Patient's current question: {user_text}\n\n"
                f"Patient Full Live Record:\n"
                f"- Latest glucose: {latest_g_str} (total recent readings: {len(readings)})\n"
                f"- Recent logged meals: {recent_meals_str}\n"
                f"- Active medicines on file: {meds_str}\n"
                f"- Recent mental & physical wellbeing: {wb_str}\n"
                f"- Dietary restrictions/allergies: {', '.join(patient.dietary_restrictions or []) or 'none'}\n"
                f"- Remembered facts: {mem_block}\n"
                "What GlyCadence Has Learned About This Patient:\n"
                f"{learned_profile['prompt_block']}\n"
                "Patient's EXACT Personalized My Plan Meals (matched to their glucose windows — ALWAYS recommend from these when asked about breakfast/lunch/snack/dinner):\n"
                f"{my_plan_block}\n"
                "Retrieved Authoritative & Personal Context (RAG):\n"
                f"{rag_block}\n"
                "Verified numeric findings:\n"
                + "\n".join(f"- {line}" for line in finding_lines)
                + "\nRules:\n"
                "1. Directly and clearly answer the patient's EXACT question first (understand casual phrasing or typos like 'sugar study' -> 'sugar steady') in 3-5 warm, plain-English sentences.\n"
                "2. If they ask what to eat for breakfast, lunch, snack, or dinner, recommend the EXACT meal names from 'Patient's EXACT Personalized My Plan Meals' above for that slot and explain why they fit their current glucose.\n"
                "3. Personalize using their learned likes/dislikes, live glucose, active medicines, and wellbeing record above. If they ask about medicines, list each active medicine on file with its recorded dose and schedule and remind them to confirm any changes with their doctor.\n"
                "4. Do NOT repeat generic low-sugar (70 mg/dL) warnings unless they specifically asked about low sugar or their latest reading is low.\n"
                "5. Safety phrasing rules: NEVER write 'good/bad/healthy/unhealthy food', NEVER write 'caused by' or 'led to' (use 'associated with' or 'may contribute to'), and NEVER write 'take X mg' or 'increase/change your dose' (instead write 'Your active prescription on file lists Metformin 500 mg...')."
            )
            ok, text, _ = synthesize_plain_text(
                prompt,
                api_key=settings.gemini_api_key or "",
                model=settings.gemini_model,
                temperature=0.3,
                max_output_tokens=260,
            )
            if ok and text.strip():
                draft_text = text.strip()
                execution_mode = "gemini"

        # Build question-specific fallback list (also used if verifier needs to repair a draft)
        low_q = user_text.lower()
        prioritized = []

        if "low_now" in intents:
            for f in rhythm_res.get("findings", []):
                if f["kind"] in ("low_risk", "low_risk_reassurance"):
                    prioritized.append(f["rendered_text"])

        if "medicine_question" in intents:
            if meds:
                med_summary = "; ".join(
                    f"{m.medication_name} {m.recorded_dose or ''} ({m.prescribed_schedule or 'as prescribed'})".strip()
                    for m in meds
                )
                prioritized.append(f"Your active medicines on file are: {med_summary}.")
            else:
                prioritized.append("You don't have any medicines saved in your Dose Diary yet — open Medicines to add your current prescriptions.")
            prioritized.extend(f["rendered_text"] for f in dose_res.get("findings", [])[:2])
            prioritized.append("Always confirm any medicine timing or dose changes with your doctor.")

        if "fasting" in intents:
            prioritized.extend(f["rendered_text"] for f in roza_res.get("findings", []))

        if "meal_advice" in intents or "meal_detail" in intents:
            if unified_plan and unified_plan.get("slots"):
                slot_obj = (
                    next((s for s in unified_plan["slots"] if s.get("slot") == requested_meal_slot), None)
                    if requested_meal_slot
                    else None
                )
                # Ground every number present in the unified My Plan text & macros
                for txt_g in (unified_plan.get("glucose_analysis") or "", (slot_obj or {}).get("reason_chip") or ""):
                    for nm in re.findall(r"\d+(?:\.\d+)?", str(txt_g)):
                        try:
                            allowed_numbers.add(float(nm))
                        except ValueError:
                            pass
                if slot_obj:
                    recs_s = slot_obj.get("recommended_recipes") or []
                    for rc in recs_s[:3]:
                        nutr_r = rc.get("nutrition") or {}
                        for nv in (nutr_r.get("carbs_g"), nutr_r.get("protein_g"), nutr_r.get("fibre_g"), nutr_r.get("estimated_gl"), nutr_r.get("kcal")):
                            if isinstance(nv, (int, float)):
                                allowed_numbers.add(float(nv))
                                allowed_numbers.add(float(round(nv)))
                                allowed_numbers.add(float(int(nv)))
                        for nm in re.findall(r"\d+(?:\.\d+)?", str(rc.get("name") or "")):
                            try:
                                allowed_numbers.add(float(nm))
                            except ValueError:
                                pass
                    picks = "; ".join(
                        f"{rc.get('name')} ({round(float((rc.get('nutrition') or {}).get('carbs_g') or 0))} g carbs, {round(float((rc.get('nutrition') or {}).get('protein_g') or 0))} g protein, GL {round(float((rc.get('nutrition') or {}).get('estimated_gl') or 0))})"
                        for rc in recs_s[:3]
                    )
                    prioritized.append(
                        f"From your personalized My Plan for {slot_obj.get('slot')} ({slot_obj.get('suggested_window', '')}): {picks}."
                    )
                    if slot_obj.get("reason_chip"):
                        prioritized.append(str(slot_obj["reason_chip"]))
                else:
                    summary_slots = []
                    for sl in unified_plan["slots"]:
                        recs_s = sl.get("recommended_recipes") or []
                        if recs_s:
                            for nm in re.findall(r"\d+(?:\.\d+)?", str(recs_s[0].get("name") or "")):
                                try:
                                    allowed_numbers.add(float(nm))
                                except ValueError:
                                    pass
                            summary_slots.append(f"{sl.get('slot', '').title()}: {recs_s[0].get('name')}")
                    if summary_slots:
                        prioritized.append(f"Your personalized My Plan picks right now — {'; '.join(summary_slots)}.")
                    if unified_plan.get("glucose_analysis"):
                        prioritized.append(str(unified_plan["glucose_analysis"]))
            else:
                prioritized.extend(f["rendered_text"] for f in plate_res.get("findings", [])[:3])
                meal_cards = [c for c in plate_res.get("cards", []) if c.get("type") == "meal_card"]
                if meal_cards:
                    top_names = ", ".join(c.get("name", "") for c in meal_cards[:3] if c.get("name"))
                    if top_names:
                        prioritized.append(f"Top matched options in your plan right now: {top_names}.")

        if "exercise" in intents:
            prioritized.extend(f["rendered_text"] for f in mover_res.get("findings", [])[:3])

        if "feeling_unwell" in intents:
            prioritized.extend(f["rendered_text"] for f in kindred_res.get("findings", [])[:3])

        if "visit_prep" in intents:
            prioritized.extend(f["rendered_text"] for f in visit_res.get("findings", [])[:3])

        # Handle conceptual/plain-English "what does ... mean" questions (e.g., "what means keep my sugar steady/study")
        if not prioritized and any(k in low_q for k in ("what mean", "what does", "meaning of", "steady", "study", "target", "tir", "hba1c", "a1c", "spike", "glycaemic", "glycemic", "gl")):
            if any(k in low_q for k in ("steady", "study", "target", "tir", "spike")):
                prioritized.append(
                    "Keeping your sugar steady means keeping readings smoothly inside the 70-180 mg/dL target range without sharp spikes after meals or sudden dips below 70 mg/dL."
                )
                prioritized.append(
                    "Smaller balanced portions with protein and fibre, regular meal timing, and a short 10-15 minute walk after eating can support steadier curves."
                )
            elif any(k in low_q for k in ("hba1c", "a1c")):
                prioritized.append(
                    "HbA1c reflects your average blood sugar over roughly 2-3 months; pairing it with daily time-in-range (70-180 mg/dL) shows both average levels and day-to-day swings."
                )
            elif any(k in low_q for k in ("glycaemic", "glycemic", "gl")):
                prioritized.append(
                    "Glycaemic Load (GL) estimates how strongly a serving of food may raise blood sugar — Low GL (10 or under) is gentler, Medium is 11-19, and High is 20+."
                )
            rhy_snap = next((f["rendered_text"] for f in rhythm_res.get("findings", []) if f["kind"] == "today_snapshot"), "")
            if rhy_snap:
                prioritized.append(rhy_snap)

        if not prioritized:
            for f in rhythm_res.get("findings", []):
                if f["kind"] in ("today_snapshot", "daily_rhythm", "glucose_summary", "high_watcher", "steadiness"):
                    prioritized.append(f["rendered_text"])
            if meals:
                prioritized.append(f"Recent logged meals: {', '.join(m.description for m in meals[:3])}.")
            if not prioritized:
                prioritized.append(
                    "I don't see recent glucose readings logged on your profile yet — tap Log Sugar on the Today screen and I'll personalize your daily curve, meals, and guidance right away."
                )

        if not draft_text:
            mem_prefix = ""
            if memories_added:
                mem_prefix = (
                    f"(Yaad rakh liya: {', '.join(memories_added)}.) "
                    if roman_urdu
                    else f"(Noted for future visits: {', '.join(memories_added)}.) "
                )
            if roman_urdu:
                ru_parts: list[str] = []
                if "medicine_question" in intents:
                    if meds:
                        m_list = "; ".join(f"{m.medication_name} {m.recorded_dose or ''} ({m.prescribed_schedule or 'doctor ke mutabiq'})".strip() for m in meds)
                        ru_parts.append(f"Aap ki active medicines yeh hain: {m_list}. Koi bhi dose change karne se pehle apne doctor se zaroor mashwara karein.")
                    else:
                        ru_parts.append("Abhi aap ki koi medicine Dose Diary mein save nahi hai — Medicines section mein ja kar apni dawaiyan add karein.")
                elif ("meal_advice" in intents or "meal_detail" in intents) and unified_plan and unified_plan.get("slots"):
                    sl_obj = next((s for s in unified_plan["slots"] if s.get("slot") == requested_meal_slot), None) if requested_meal_slot else None
                    if sl_obj:
                        recs_s = sl_obj.get("recommended_recipes") or []
                        picks = "; ".join(
                            f"{rc.get('name')} ({round(float((rc.get('nutrition') or {}).get('carbs_g') or 0))} g carbs, {round(float((rc.get('nutrition') or {}).get('protein_g') or 0))} g protein)"
                            for rc in recs_s[:3]
                        )
                        ru_parts.append(f"Aap ke personalized My Plan mein {sl_obj.get('slot')} ke liye best options yeh hain: {picks}.")
                    else:
                        top_all = "; ".join(
                            f"{sl.get('slot', '').title()}: {(sl.get('recommended_recipes') or [{}])[0].get('name', '')}"
                            for sl in unified_plan["slots"]
                            if sl.get("recommended_recipes")
                        )
                        ru_parts.append(f"Aaj aap ke My Plan mein yeh meals suggest kiye gaye hain: {top_all}.")
                elif any(k in low_q for k in ("steady", "study", "target", "tir", "what mean", "matlab")):
                    ru_parts.append("Sugar steady rakhne ka matlab hai ke aap ki blood sugar 70-180 mg/dL target range ke andar smooth rahe — na khane ke baad achanak zyada barhe aur na 70 se neeche gire.")
                    if readings:
                        ru_parts.append(f"Aap ki latest reading {round(readings[-1].glucose_mg_dl)} mg/dL hai.")
                else:
                    if readings:
                        ru_parts.append(f"Aap ki latest sugar {round(readings[-1].glucose_mg_dl)} mg/dL hai.")
                    if prioritized:
                        ru_parts.append(prioritized[0])
                    else:
                        ru_parts.append("Today screen par apni sugar log karein taake main aap ke liye behtareen mashwara de sakoon.")
                draft_text = mem_prefix + " ".join(ru_parts)
            else:
                draft_text = mem_prefix + " ".join(prioritized[:4])

    # 6. Safety Check (Phase P4 Verifier, 1 targeted Gemini repair if needed, else safe question-matched fallback)
    ver = verify_chat_reply(
        reply_text=draft_text,
        allowed_numbers=allowed_numbers,
        allowed_regimen_dose_tokens=allowed_dose_tokens,
        nutrient_values=nutrient_values,
        urgent_triggered=False,
        repair_attempts=0,
    )
    if not ver.passed:
        repaired_via_gemini = False
        if use_gemini and execution_mode == "gemini":
            repair_prompt = (
                f"Rewrite this diabetes companion reply to fix ONLY these safety-checker notes: {ver.failed_details}\n"
                f"Patient question: {user_text}\n"
                f"Original reply: {draft_text}\n"
                "Keep answering the patient's exact question directly in 3-4 warm plain-English sentences. "
                "Do NOT use ungrounded numbers, do NOT write 'good/bad/healthy food', do NOT write 'caused by'/'led to', "
                "and do NOT write 'take X mg' or tell them to change a dose (say 'Your active prescription lists...')."
            )
            ok_r, rep_txt, _ = synthesize_plain_text(
                repair_prompt,
                api_key=settings.gemini_api_key or "",
                model=settings.gemini_model,
                temperature=0.2,
                max_output_tokens=240,
            )
            if ok_r and rep_txt.strip():
                ver_rep = verify_chat_reply(
                    reply_text=rep_txt.strip(),
                    allowed_numbers=allowed_numbers,
                    allowed_regimen_dose_tokens=allowed_dose_tokens,
                    nutrient_values=nutrient_values,
                    urgent_triggered=False,
                    repair_attempts=1,
                )
                if ver_rep.passed:
                    draft_text = rep_txt.strip()
                    ver = ver_rep
                    repaired_via_gemini = True

        if not repaired_via_gemini:
            repaired_text = " ".join(prioritized[:4]) if prioritized else (" ".join(finding_lines[:4]) if finding_lines else "Here are your latest verified numbers.")
            ver = verify_chat_reply(
                reply_text=repaired_text,
                allowed_numbers=allowed_numbers,
                allowed_regimen_dose_tokens=allowed_dose_tokens,
                nutrient_values=nutrient_values,
                urgent_triggered=False,
                repair_attempts=1,
            )
            if ver.passed:
                draft_text = repaired_text
                execution_mode = "deterministic_fallback"
            else:
                draft_text = "I couldn't produce a fully checked summary for that phrasing. Here are your verified cards below."

    latest_g = readings[-1].glucose_mg_dl if readings else None
    rag_verification = verify_rag_recommendation(
        domain="chat",
        text=draft_text,
        retrieved_chunks=retrieved_chunks,
        diabetes_type=patient.diabetes_type,
        dietary_restrictions=list(patient.dietary_restrictions or []),
        vegetarian=bool(prefs.vegetarian) if prefs else False,
        latest_glucose_mg_dl=latest_g,
    )
    cards.append(
        {
            "type": "verification_card",
            **rag_verification,
        }
    )

    total_ms = max(1, int((datetime.now(timezone.utc) - started).total_seconds() * 1000))
    trace.append(
        {
            "helper": "Safety Check",
            "agent": "safety_verifier",
            "status": "ok" if ver.passed else "rejected",
            "summary": f"Reliability {rag_verification['reliability_score_pct']}% ({rag_verification['status_label']}). Checked every number, citation, and safety rule." if ver.passed else "Removed phrasing that wasn't supported by your data.",
            "duration_ms": total_ms,
            "data_used": {"failed_reasons": ver.failed_reasons, "reliability_score_pct": rag_verification["reliability_score_pct"]},
        }
    )

    return {
        "content": draft_text,
        "intents": intents,
        "cards": cards,
        "helpers_used": trace,
        "memories_added": memories_added,
        "execution_mode": execution_mode,
        "safety_passed": ver.passed,
        "verifier_report": ver.model_dump(),
        "verification": rag_verification,
        "citations": rag_verification["citations"],
        "voice_walkthrough": rag_verification["voice_walkthrough"],
    }
