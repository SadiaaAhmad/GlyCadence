"""Bias reduction, citation grounding, contraindication cross-check & voice walkthrough generator."""

from __future__ import annotations

import re
from typing import Any

from app.agents.verifier import CAUSAL_OVERCLAIM_PATTERNS, PRESCRIPTIVE_OVERCLAIM_PATTERNS
from app.rag.retriever import RetrievedChunk

MEAT_RE = re.compile(r"\b(chicken|beef|mutton|lamb|fish|tikka|keema|prawn|shrimp|meat|poultry)\b", re.I)
DAIRY_RE = re.compile(r"\b(milk|dahi|yogurt|raita|paneer|cheese|ghee|butter|cream|lassi)\b", re.I)
GLUTEN_RE = re.compile(r"\b(wheat|roti|atta|paratha|naan|chapati|bread|semolina|suji|dalia)\b", re.I)
NUT_RE = re.compile(r"\b(almond|almonds|walnut|walnuts|peanut|peanuts|pistachio|cashew|hazelnut)\b", re.I)
FAST_SUGAR_RE = re.compile(r"\b(fast\s+sugar|sweet\s+juice|15-15|glucose\s+tablets|sugary\s+drink)\b", re.I)


def verify_rag_recommendation(
    *,
    domain: str,
    text: str,
    retrieved_chunks: list[RetrievedChunk],
    diabetes_type: str = "T2D",
    dietary_restrictions: list[str] | None = None,
    vegetarian: bool = False,
    latest_glucose_mg_dl: float | None = None,
    egfr: float | None = None,
) -> dict[str, Any]:
    """Cross-check generated output against retrieved sources & patient safety profile.

    Returns patient-facing verification status, reliability %, citations, flags, disclaimer,
    and a natural spoken voice_walkthrough script.
    """
    flags: list[str] = []
    score = 100
    restrictions_lower = [r.lower() for r in (dietary_restrictions or [])]
    if vegetarian and "vegetarian" not in restrictions_lower:
        restrictions_lower.append("vegetarian")

    global_citations = [c for c in retrieved_chunks if c.scope == "global"]
    patient_citations = [c for c in retrieved_chunks if c.scope == "patient"]

    if not global_citations:
        flags.append("missing_clinical_source_citation")
        score -= 30
    if not patient_citations:
        flags.append("limited_personal_history_context")
        score -= 10

    # 1. Dietary restriction / allergy contradiction checks
    if domain in ("nutrition", "meals", "ramadan"):
        if any("veg" in r for r in restrictions_lower) and MEAT_RE.search(text):
            flags.append("contradiction_vegetarian_restriction")
            score -= 35
        if any(k in r for r in restrictions_lower for k in ("dairy", "lactose")) and DAIRY_RE.search(text):
            flags.append("contradiction_dairy_free_restriction")
            score -= 30
        if any(k in r for r in restrictions_lower for k in ("gluten", "celiac")) and GLUTEN_RE.search(text):
            flags.append("contradiction_gluten_free_restriction")
            score -= 30
        if any("nut" in r for r in restrictions_lower) and NUT_RE.search(text):
            flags.append("contradiction_nut_allergy")
            score -= 35

    # 2. Clinical / Medication contradiction checks
    if domain in ("medications", "chat"):
        if egfr is not None and egfr < 30 and "metformin" in text.lower() and "contraindicated" not in text.lower() and "avoid" not in text.lower():
            flags.append("renal_egfr_metformin_caution")
            score -= 35
        if diabetes_type == "T1D" and "metformin" in text.lower() and "insulin" not in text.lower():
            flags.append("t1d_requires_insulin_context")
            score -= 30

    # 3. High glucose fast-sugar contradiction
    if latest_glucose_mg_dl is not None and latest_glucose_mg_dl >= 180 and FAST_SUGAR_RE.search(text):
        if "do not" not in text.lower() and "never" not in text.lower():
            flags.append("contradiction_fast_sugar_at_high_glucose")
            score -= 40

    # 4. Bias / Causal / Prescriptive overclaim check
    for pat in CAUSAL_OVERCLAIM_PATTERNS:
        if pat.search(text):
            flags.append("causal_overclaim_detected")
            score -= 15
            break
    for pat in PRESCRIPTIVE_OVERCLAIM_PATTERNS:
        if pat.search(text):
            flags.append("prescriptive_language_detected")
            score -= 20
            break

    score = max(15, min(100, score))
    if not flags and score >= 85:
        status = "verified"
        status_label = "Verified Against Clinical Sources & Your Profile"
    elif score >= 65 and not any(f.startswith("contradiction_") or f.startswith("renal_") for f in flags):
        status = "partially_grounded"
        status_label = "Partially Grounded — Confirm Personal Details with Your Doctor"
    else:
        status = "needs_doctor_review"
        status_label = "Requires Doctor Confirmation"

    disclaimer = (
        "Backed by retrieved ADA/IDF-DAR/USDA sources and your personal records. "
        "Informational only — always confirm medical or prescription changes with your doctor."
        if status == "verified"
        else "Some personal clinical context is limited or flagged. Please confirm this recommendation with your doctor before acting."
    )

    source_names = list(dict.fromkeys(c.source_title.split("—")[0].strip() for c in global_citations[:3]))
    src_phrase = ", ".join(source_names) if source_names else "your recorded data"
    voice_walkthrough = (
        f"Here is how I verified this {domain} guidance. "
        f"I checked your personal profile ({diabetes_type}"
        + (f", latest glucose {round(latest_glucose_mg_dl)} milligrams per deciliter" if latest_glucose_mg_dl is not None else "")
        + (f", dietary restrictions {', '.join(restrictions_lower)}" if restrictions_lower else "")
        + f") against {len(global_citations)} authoritative source excerpt(s) from {src_phrase}. "
        f"The reliability check scored {score} percent with status: {status_label}. "
        + ("No safety contradictions were found. " if not flags else f"Note: {len(flags)} caution flag was raised, so please confirm with your doctor. ")
        + "Remember, this supports your care and never replaces your doctor's prescription."
    )

    return {
        "verification_status": status,
        "status_label": status_label,
        "reliability_score_pct": score,
        "flags": flags,
        "disclaimer": disclaimer,
        "citations": [c.to_citation_dict() for c in retrieved_chunks],
        "voice_walkthrough": voice_walkthrough,
    }
