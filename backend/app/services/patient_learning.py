"""Shared Patient Learning & Memory Engine across ALL GlyCadence agents.

Extracts structured facts from patient conversations (Cadie & Kindred), meal logs,
glucose readings, and wellbeing check-ins, persists them to PatientMemory, and
exposes:
  1. `extract_and_learn_from_text(...)` — continuous learning from every user turn
  2. `build_learned_patient_profile(...)` — unified profile consumed by Cadie, Kindred,
     My Plan / Plate, Kitchen Chef, Dose Diary, Mover, and Roza Guide
  3. `synthesize_kindred_doctor_insights(...)` — clinical synthesis of what Kindred
     learned for the Doctor Visit Report (never dumping raw chat greetings)
"""

from __future__ import annotations

from datetime import datetime, timezone
import re
from statistics import mean
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.llm import _is_gemini_key_usable, synthesize_plain_text
from app.core.config import get_settings
from app.models import (
    ChatMessage,
    GlucoseReading,
    Meal,
    Patient,
    PatientMemory,
    PatientPreferences,
    WellbeingRecord,
)


VALID_FACT_TYPES = frozenset({"diet_preference", "routine", "medical_context", "goal", "other"})


def _add_unique_memory(
    db: Session,
    patient: Patient,
    fact_type: str,
    fact_text: str,
    confidence: str = "high",
) -> str | None:
    cleaned = fact_text.strip()
    if not cleaned:
        return None
    safe_fact_type = fact_type if fact_type in VALID_FACT_TYPES else "other"
    existing = list(
        db.scalars(
            select(PatientMemory).where(
                PatientMemory.patient_id == patient.id,
                PatientMemory.deleted_at.is_(None),
            )
        ).all()
    )
    low_new = cleaned.lower()
    for ex in existing:
        if ex.fact_text.strip().lower() == low_new:
            return None
    mem = PatientMemory(
        id=uuid.uuid4(),
        patient_id=patient.id,
        cohort_type=patient.cohort_type,
        fact_type=safe_fact_type,
        fact_text=cleaned[:280],
        confidence=confidence,
        created_at=datetime.now(timezone.utc),
    )
    db.add(mem)
    db.flush()
    return cleaned


def extract_and_learn_from_text(
    db: Session,
    patient: Patient,
    text: str,
    *,
    source: str = "chat",
) -> list[str]:
    """Learn persistent food likes/dislikes, allergies, routines, emotional triggers & symptoms from user messages."""
    learned: list[str] = []
    raw = text.strip()
    if not raw or len(raw) < 4:
        return learned
    low = raw.lower()

    # 1. Food dislikes / avoidances
    dislike_matches = re.findall(
        r"\b(?:i\s+(?:hate|dislike|don'?t\s+like|do\s+not\s+like|can'?t\s+eat|cannot\s+eat|avoid|never\s+eat)|no\s+more)\s+([a-z][a-z\s]{1,32}?)(?:[.,!?;]|$|\band\b|\bbecause\b|\bbut\b)",
        low,
    )
    for item in dislike_matches:
        food = item.strip(" .,-")
        if food and len(food) >= 2 and food not in ("it", "this", "that", "them", "anything", "nothing"):
            added = _add_unique_memory(db, patient, "diet_preference", f"Avoids/dislikes: {food}")
            if added:
                learned.append(added)

    # 2. Food likes / favorites
    like_matches = re.findall(
        r"\b(?:i\s+(?:love|really\s+like|prefer|enjoy\s+eating|crave)|my\s+fav(?:ou?rite)?\s+(?:food|meal|dish)\s+is)\s+([a-z][a-z\s]{1,32}?)(?:[.,!?;]|$|\band\b|\bbecause\b|\bbut\b)",
        low,
    )
    for item in like_matches:
        food = item.strip(" .,-")
        if food and len(food) >= 2 and food not in ("it", "this", "that", "you", "talking", "to"):
            added = _add_unique_memory(db, patient, "diet_preference", f"Enjoys/prefers: {food}")
            if added:
                learned.append(added)

    # 3. Allergies & dietary restrictions
    allergy_matches = re.findall(
        r"\b(?:allergic\s+to|intolerant\s+to|cannot\s+have|can'?t\s+have)\s+([a-z][a-z\s]{1,28}?)(?:[.,!?;]|$|\band\b)",
        low,
    )
    for item in allergy_matches:
        alg = item.strip(" .,-")
        if alg and len(alg) >= 2:
            added = _add_unique_memory(db, patient, "diet_preference", f"Allergy/intolerance: {alg}")
            if added:
                learned.append(added)
            cur_restr = list(patient.dietary_restrictions or [])
            if alg not in [r.lower() for r in cur_restr]:
                patient.dietary_restrictions = [*cur_restr, alg]

    if re.search(r"\b(?:i'?m|i\s+am)\s+vegetarian\b", low):
        added = _add_unique_memory(db, patient, "diet_preference", "Patient follows a vegetarian diet")
        if added:
            learned.append(added)
        prefs = db.scalar(select(PatientPreferences).where(PatientPreferences.patient_id == patient.id))
        if prefs:
            prefs.vegetarian = True

    # 4. Emotional triggers & mental wellbeing themes (clean synthesized labels, never raw greetings)
    trigger_rules = [
        (r"\b(exam|exams|test|university|college|assignment|grades|study|studying)\b", "Emotional stressor: academic / exam pressure"),
        (r"\b(work|office|boss|job|deadline|career)\b", "Emotional stressor: work / deadline pressure"),
        (r"\b(family|parents|mother|father|husband|wife|in-laws|relationship|fight|argued)\b", "Emotional stressor: family or relationship strain"),
        (r"\b(anxious|anxiety|panic|overthink|worried|worry|nervous)\b", "Emotional theme: recurring anxiety / overthinking"),
        (r"\b(sad|crying|cry|depress|hopeless|empty|lonely|alone)\b", "Emotional theme: low mood / feeling unsupported or lonely"),
        (r"\b(burnout|burned\s+out|burnt\s+out|overwhelmed|exhausted|drained|tired\s+of\s+diabetes)\b", "Emotional theme: diabetes/life burnout & emotional overwhelm"),
        (r"\b(insomnia|can'?t\s+sleep|cannot\s+sleep|poor\s+sleep|waking\s+up\s+at\s+night|no\s+sleep)\b", "Sleep pattern: difficulty sleeping or disrupted rest"),
    ]
    for pat, label in trigger_rules:
        if re.search(pat, low):
            added = _add_unique_memory(db, patient, "medical_context", label)
            if added:
                learned.append(added)

    # 5. Physical symptom patterns (important for Doctor Visit Report)
    symptom_rules = [
        (r"\b(tingl|numb|pins\s+and\s+needles|feet\s+hurt|foot\s+pain)\b", "Physical symptom noted: foot/nerve tingling or numbness"),
        (r"\b(blur|blurry|vision|eyes\s+hurt)\b", "Physical symptom noted: visual blurriness"),
        (r"\b(dizzy|lightheaded|faint|shaky|sweating)\b", "Physical symptom noted: dizziness or shakiness"),
        (r"\b(headache|migraine|nausea|vomit|fever|sick)\b", "Physical symptom noted: headache / acute unwell feeling"),
    ]
    for pat, label in symptom_rules:
        if re.search(pat, low):
            added = _add_unique_memory(db, patient, "medical_context", label)
            if added:
                learned.append(added)

    # 6. Routine / lifestyle habits
    if re.search(r"\b(walk|walking|gym|yoga|workout|exercise|jog|run)\b", low) and re.search(r"\b(morning|evening|night|after\s+dinner|after\s+lunch|daily|every\s+day)\b", low):
        added = _add_unique_memory(db, patient, "routine", f"Activity habit ({source}): {raw[:140]}")
        if added:
            learned.append(added)
    if re.search(r"\b(dinner|lunch|breakfast|eat|sleep|wake)\b", low) and re.search(r"\b(\d{1,2}\s*(?:am|pm)|late\s+night|early\s+morning)\b", low):
        added = _add_unique_memory(db, patient, "routine", f"Schedule habit: {raw[:140]}")
        if added:
            learned.append(added)

    return learned


def build_learned_patient_profile(db: Session, patient: Patient) -> dict[str, Any]:
    """Assemble everything ALL agents have learned about this patient for deep personalization."""
    memories = list(
        db.scalars(
            select(PatientMemory)
            .where(PatientMemory.patient_id == patient.id, PatientMemory.deleted_at.is_(None))
            .order_by(PatientMemory.created_at.desc())
            .limit(40)
        ).all()
    )
    liked_foods: list[str] = []
    disliked_foods: list[str] = []
    restrictions: list[str] = list(patient.dietary_restrictions or [])
    emotional_themes: list[str] = []
    routine_habits: list[str] = []
    symptom_patterns: list[str] = []
    other_facts: list[str] = []

    for m in memories:
        ft = (m.fact_type or "").lower()
        txt = m.fact_text.strip()
        low_t = txt.lower()
        if low_t.startswith("enjoys/prefers:"):
            liked_foods.append(txt.split(":", 1)[1].strip())
        elif low_t.startswith("avoids/dislikes:"):
            disliked_foods.append(txt.split(":", 1)[1].strip())
        elif low_t.startswith("allergy/intolerance:") or "vegetarian" in low_t:
            restrictions.append(txt)
        elif low_t.startswith(("emotional stressor:", "emotional theme:", "sleep pattern:")):
            emotional_themes.append(txt)
        elif low_t.startswith("physical symptom noted:"):
            symptom_patterns.append(txt)
        elif ft == "routine" or low_t.startswith(("activity habit", "schedule habit")):
            routine_habits.append(txt)
        elif not low_t.startswith("wellbeing check-in"):
            other_facts.append(txt)

    # Deduplicate while preserving recency
    def _dedup(items: list[str], limit: int = 6) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for x in items:
            k = x.lower().strip()
            if k and k not in seen:
                seen.add(k)
                out.append(x)
            if len(out) >= limit:
                break
        return out

    liked_foods = _dedup(liked_foods)
    disliked_foods = _dedup(disliked_foods)
    restrictions = _dedup(restrictions)
    emotional_themes = _dedup(emotional_themes)
    routine_habits = _dedup(routine_habits)
    symptom_patterns = _dedup(symptom_patterns)
    other_facts = _dedup(other_facts, limit=4)

    lines: list[str] = []
    if liked_foods:
        lines.append(f"Foods patient enjoys: {', '.join(liked_foods)}")
    if disliked_foods:
        lines.append(f"Foods patient dislikes/avoids (DO NOT recommend): {', '.join(disliked_foods)}")
    if restrictions:
        lines.append(f"Dietary restrictions/allergies: {', '.join(restrictions)}")
    if emotional_themes:
        lines.append(f"Learned emotional & wellbeing themes: {'; '.join(emotional_themes)}")
    if routine_habits:
        lines.append(f"Learned daily routine habits: {'; '.join(routine_habits)}")
    if symptom_patterns:
        lines.append(f"Physical symptoms noted: {'; '.join(symptom_patterns)}")
    if other_facts:
        lines.append(f"Other remembered context: {'; '.join(other_facts)}")

    return {
        "liked_foods": liked_foods,
        "disliked_foods": disliked_foods,
        "restrictions": restrictions,
        "emotional_themes": emotional_themes,
        "routine_habits": routine_habits,
        "symptom_patterns": symptom_patterns,
        "prompt_block": "\n".join(f"- {ln}" for ln in lines) if lines else "- Still learning personal preferences from your chats and daily logs.",
    }


def synthesize_kindred_doctor_insights(
    db: Session,
    *,
    patient: Patient,
    wellbeing: list[WellbeingRecord],
    kindred_messages: list[ChatMessage],
    readings: list[GlucoseReading],
) -> dict[str, Any]:
    """Synthesize clinical, doctor-ready takeaways of what Kindred LEARNED — never raw chat greetings."""
    profile = build_learned_patient_profile(db, patient)
    patient_chat_lines = [
        m.content.strip()
        for m in kindred_messages
        if m.role == "patient" and len(m.content.strip()) >= 8
    ]
    # Also scan any historical check-in notes so older records are learned even before this upgrade
    for w in wellbeing[:10]:
        if w.mood_notes:
            extract_and_learn_from_text(db, patient, w.mood_notes, source="wellbeing")
    for msg in patient_chat_lines[-10:]:
        extract_and_learn_from_text(db, patient, msg, source="kindred")
    db.flush()
    profile = build_learned_patient_profile(db, patient)

    stress_vals = [w.stress_score for w in wellbeing if w.stress_score is not None]
    fatigue_vals = [w.fatigue_score for w in wellbeing if w.fatigue_score is not None]
    sleep_vals = [w.sleep_hours for w in wellbeing if w.sleep_hours is not None]
    illness_count = sum(1 for w in wellbeing if w.illness_flag)

    avg_stress = round(mean(stress_vals), 1) if stress_vals else None
    avg_fatigue = round(mean(fatigue_vals), 1) if fatigue_vals else None
    avg_sleep = round(mean(sleep_vals), 1) if sleep_vals else None

    recent_g = [float(r.glucose_mg_dl) for r in readings[-30:]]
    high_g = sum(1 for v in recent_g if v >= 180)
    low_g = sum(1 for v in recent_g if v < 70)

    learned_takeaways: list[str] = []

    # Try Gemini clinical synthesis first for crisp doctor-ready summary
    settings = get_settings()
    if (patient_chat_lines or wellbeing) and _is_gemini_key_usable(settings.gemini_api_key):
        chat_sample = "\n".join(f"- {c[:200]}" for c in patient_chat_lines[-8:]) or "none"
        score_line = (
            f"Avg stress: {avg_stress or 'n/a'}/5, avg fatigue: {avg_fatigue or 'n/a'}/5, "
            f"avg sleep: {avg_sleep or 'n/a'}h, unwell flags: {illness_count}, "
            f"recent glucose highs (>=180): {high_g}, lows (<70): {low_g}."
        )
        prompt = (
            f"You are Kindred preparing a concise Doctor Visit Report summary for {patient.display_name}'s clinician.\n"
            f"Extracted themes: {profile['emotional_themes'] or 'none'}.\n"
            f"Physical symptoms noted: {profile['symptom_patterns'] or 'none'}.\n"
            f"Structured check-in metrics: {score_line}\n"
            f"Recent patient wellbeing reflections (DO NOT quote greetings like 'hi i need to talk' verbatim — synthesize clinical insights!):\n{chat_sample}\n\n"
            "Write 3 concise, professional, clinician-friendly bullet takeaways (1 sentence each, starting with a category like 'Emotional Wellbeing:', 'Sleep & Energy:', 'Physical Symptoms & Care Context:') "
            "summarizing what Kindred learned about the patient's mental health, stressors, energy, and symptom patterns. "
            "Output ONLY the 3 bullets separated by newlines, no raw greetings, no markdown bold."
        )
        ok, raw, _ = synthesize_plain_text(prompt, api_key=settings.gemini_api_key or "", model=settings.gemini_model, temperature=0.2)
        if ok and raw:
            lines = [re.sub(r"^[\-\*•\d\.\)\s]+", "", ln).strip() for ln in raw.splitlines() if ln.strip()]
            learned_takeaways = [ln for ln in lines if len(ln) > 15][:4]

    # Deterministic clinical takeaway synthesis (never dumps raw chat text like "hi i need to talk")
    if not learned_takeaways:
        if profile["emotional_themes"]:
            clean_themes = [
                re.sub(r"^(Emotional stressor:|Emotional theme:|Sleep pattern:)\s*", "", t, flags=re.I)
                for t in profile["emotional_themes"][:3]
            ]
            learned_takeaways.append(
                f"Emotional Wellbeing: Kindred identified recurring themes of {', '.join(clean_themes)} across recent conversations."
            )
        elif patient_chat_lines or wellbeing:
            learned_takeaways.append(
                f"Emotional Wellbeing: Patient initiated {max(len(patient_chat_lines), len(wellbeing))} wellbeing check-in(s) seeking emotional support; worth checking in gently on daily coping and diabetes distress."
            )

        metric_bits = []
        if avg_stress is not None:
            metric_bits.append(f"average stress {avg_stress}/5")
        if avg_fatigue is not None:
            metric_bits.append(f"fatigue {avg_fatigue}/5")
        if avg_sleep is not None:
            metric_bits.append(f"sleep {avg_sleep}h/night")
        if metric_bits:
            learned_takeaways.append(f"Sleep & Energy Check-Ins: Logged {', '.join(metric_bits)}.")

        if profile["symptom_patterns"] or illness_count > 0:
            sym_clean = [
                re.sub(r"^Physical symptom noted:\s*", "", s, flags=re.I)
                for s in profile["symptom_patterns"][:3]
            ]
            sym_str = ", ".join(sym_clean) if sym_clean else f"{illness_count} sick-day/unwell flag(s)"
            learned_takeaways.append(f"Physical Symptoms Flagged: {sym_str} — recommend clinical follow-up during this visit.")
        elif patient_chat_lines or wellbeing:
            learned_takeaways.append("Physical Symptoms: No acute sick-day, vision, or neuropathy red-flag symptoms reported recently.")

        if (profile["emotional_themes"] or (avg_stress is not None and avg_stress >= 3.5)) and high_g > 0:
            learned_takeaways.append(
                f"Glucose & Stress Context: Emotional stress overlapped with {high_g} elevated reading(s) (>=180 mg/dL) in recent logs (descriptive co-occurrence, not causal)."
            )

    if not learned_takeaways:
        learned_takeaways = [
            "No wellbeing conversations or check-ins logged yet — chat with Kindred so your emotional and physical insights are summarized here for your doctor."
        ]

    headline = learned_takeaways[0]
    return {
        "headline": headline,
        "takeaways": learned_takeaways,
        "emotional_themes": profile["emotional_themes"],
        "symptom_patterns": profile["symptom_patterns"],
        "avg_stress": avg_stress,
        "avg_fatigue": avg_fatigue,
        "avg_sleep_hours": avg_sleep,
        "sessions_analyzed": len(patient_chat_lines) + len(wellbeing),
    }
