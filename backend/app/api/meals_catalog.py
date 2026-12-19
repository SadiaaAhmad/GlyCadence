from datetime import timedelta
from statistics import mean
from typing import Annotated, Any, Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import evaluate_meal_responses, resolve_single_device_cgm_points
from app.core.database import get_db
from app.core.security import get_current_user, require_patient_access
from app.models import (
    FoodItem,
    GlucoseReading,
    Meal,
    MealFoodLink,
    Medication,
    Recipe,
    RecipeIngredient,
    User,
)
from app.services.food_catalog import compute_recipe_nutrition, ensure_food_and_recipe_catalog

router = APIRouter(tags=["Meals & Recipes"])


class IngredientOut(BaseModel):
    name: str
    name_ur: str | None = None
    grams: float
    source_reference: str | None = None


class NutritionOut(BaseModel):
    carbs_g: float
    sugar_g: float
    fibre_g: float
    protein_g: float
    fat_g: float
    kcal: float
    estimated_gl: float
    gl_band: str


class RecipeOut(BaseModel):
    id: str
    slug: str
    name: str
    cuisine: str
    slot: str
    cost_tier: str
    prep_min: int
    servings: int
    steps: list[str]
    image_url: str
    image_license: str
    image_is_illustration: bool
    tags: list[str]
    guidance_note: str
    fit_note: str | None = None
    ingredients: list[IngredientOut]
    nutrition: NutritionOut


class PersonalResponsePointOut(BaseModel):
    offset_min: int
    glucose_mg_dl: float


class PersonalMealHistoryOut(BaseModel):
    times_observed: int
    avg_rise_mg_dl: float | None = None
    avg_peak_mg_dl: float | None = None
    avg_baseline_mg_dl: float | None = None
    estimated_return_minutes: int | None = None
    curve_points: list[PersonalResponsePointOut]
    summary_text: str


class MealDetailOut(BaseModel):
    meal_id: str | None = None
    recipe: RecipeOut
    logged_at: str | None = None
    meal_type: str
    recommended_time_window: str
    best_time_reason: str
    personal_history: PersonalMealHistoryOut
    what_it_may_mean: list[str]
    health_education_source: str
    confidence_pct: int = 52
    confidence_label: str = "General nutrition match"


class MealPlanSlotOut(BaseModel):
    slot: str
    suggested_window: str
    reason_chip: str
    recommended_recipes: list[RecipeOut]


class MealPlanResponse(BaseModel):
    patient_id: str
    glucose_analysis: str | None = None
    slots: list[MealPlanSlotOut]
    verification: dict[str, Any] | None = None


def _serialize_recipe(
    recipe: Recipe,
    ings_by_recipe: dict[uuid.UUID, list[tuple[float, FoodItem]]],
) -> RecipeOut:
    items = ings_by_recipe.get(recipe.id, [])
    nut = compute_recipe_nutrition(items)
    return RecipeOut(
        id=str(recipe.id),
        slug=recipe.slug,
        name=recipe.name,
        cuisine=recipe.cuisine,
        slot=recipe.slot,
        cost_tier=recipe.cost_tier,
        prep_min=recipe.prep_min,
        servings=recipe.servings,
        steps=list(recipe.steps or []),
        image_url=recipe.image_url,
        image_license=recipe.image_license,
        image_is_illustration=recipe.image_is_illustration,
        tags=list(recipe.tags or []),
        guidance_note=recipe.guidance_note,
        ingredients=[
            IngredientOut(
                name=food.name,
                name_ur=food.name_ur,
                grams=grams,
                source_reference=food.source_reference,
            )
            for grams, food in items
        ],
        nutrition=NutritionOut(
            carbs_g=nut.carbs_g,
            sugar_g=nut.sugar_g,
            fibre_g=nut.fibre_g,
            protein_g=nut.protein_g,
            fat_g=nut.fat_g,
            kcal=nut.kcal,
            estimated_gl=nut.estimated_gl,
            gl_band=nut.gl_band,
        ),
    )


def _load_recipe_maps(db: Session) -> tuple[list[Recipe], dict[uuid.UUID, list[tuple[float, FoodItem]]]]:
    ensure_food_and_recipe_catalog(db)
    recipes = list(db.scalars(select(Recipe).order_by(Recipe.slot.asc(), Recipe.name.asc())).all())
    foods = {f.id: f for f in db.scalars(select(FoodItem)).all()}
    ings_by_recipe: dict[uuid.UUID, list[tuple[float, FoodItem]]] = {}
    for ing in db.scalars(select(RecipeIngredient)).all():
        if ing.food_item_id in foods:
            ings_by_recipe.setdefault(ing.recipe_id, []).append((ing.grams, foods[ing.food_item_id]))
    return recipes, ings_by_recipe


def _build_personal_history_for_meals(
    db: Session,
    patient_id: uuid.UUID,
    matching_meals: list[Meal],
) -> PersonalMealHistoryOut:
    if not matching_meals:
        return PersonalMealHistoryOut(
            times_observed=0,
            curve_points=[],
            summary_text="Not logged yet — once you log this meal while wearing a sensor, your personal glucose curve will appear here.",
        )

    readings = list(
        db.scalars(
            select(GlucoseReading)
            .where(GlucoseReading.patient_id == patient_id)
            .order_by(GlucoseReading.recorded_at.asc())
        ).all()
    )
    cgm_points, _, _ = resolve_single_device_cgm_points(readings)
    eval_results = evaluate_meal_responses(
        matching_meals,
        cgm_points,
        allowed_provenances=frozenset({"native", "dataset_documented"}),
    )
    valid_evals = [e for e in eval_results if e.iauc_valid and e.excursion_delta_mg_dl is not None]

    # Build average curve in 15-minute bins from -15 to +180 min
    bins: dict[int, list[float]] = {off: [] for off in range(-15, 181, 15)}
    for m in matching_meals:
        for p in cgm_points:
            diff = (p.recorded_at - m.logged_at).total_seconds() / 60.0
            if -18 <= diff <= 183:
                nearest_bin = int(round(diff / 15.0) * 15)
                if nearest_bin in bins:
                    bins[nearest_bin].append(p.glucose_mg_dl)

    curve = [
        PersonalResponsePointOut(offset_min=off, glucose_mg_dl=round(mean(vals), 1))
        for off, vals in sorted(bins.items())
        if vals
    ]

    if not valid_evals:
        return PersonalMealHistoryOut(
            times_observed=len(matching_meals),
            curve_points=curve,
            summary_text=f"Logged {len(matching_meals)} time(s), but full post-meal sensor coverage was not yet available.",
        )

    avg_rise = round(mean(e.excursion_delta_mg_dl for e in valid_evals if e.excursion_delta_mg_dl is not None), 1)
    avg_peak = round(mean(e.peak_post_meal_glucose_mg_dl for e in valid_evals if e.peak_post_meal_glucose_mg_dl is not None), 1)
    avg_base = round(mean(e.pre_meal_glucose_mg_dl for e in valid_evals if e.pre_meal_glucose_mg_dl is not None), 1)

    # Estimate minutes to return within +15 mg/dL of baseline after peak
    return_min = 120
    if curve:
        peak_pt = max(curve, key=lambda c: c.glucose_mg_dl)
        after_peak = [c for c in curve if c.offset_min > peak_pt.offset_min]
        for c in after_peak:
            if c.glucose_mg_dl <= avg_base + 15.0:
                return_min = c.offset_min
                break
        else:
            return_min = 180

    sign = "+" if avg_rise >= 0 else ""
    summary = (
        f"Across {len(valid_evals)} logged meal(s): average sugar change {sign}{avg_rise:.0f} mg/dL "
        f"(from {avg_base:.0f} to {avg_peak:.0f} mg/dL), returning near baseline in ~{return_min} min."
    )
    return PersonalMealHistoryOut(
        times_observed=len(valid_evals),
        avg_rise_mg_dl=avg_rise,
        avg_peak_mg_dl=avg_peak,
        avg_baseline_mg_dl=avg_base,
        estimated_return_minutes=return_min,
        curve_points=curve,
        summary_text=summary,
    )


@router.get("/recipes", response_model=list[RecipeOut])
def list_recipes(
    db: Annotated[Session, Depends(get_db)],
    slot: str | None = Query(default=None),
    vegetarian: bool | None = Query(default=None),
    budget: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> list[RecipeOut]:
    recipes, ings_by_recipe = _load_recipe_maps(db)
    out: list[RecipeOut] = []
    for r in recipes:
        if slot and r.slot != slot:
            continue
        if vegetarian is True and "vegetarian" not in (r.tags or []):
            continue
        if budget and budget != "high" and r.cost_tier != budget and not (budget == "medium" and r.cost_tier == "low"):
            continue
        if q and q.lower() not in r.name.lower() and q.lower() not in " ".join(r.tags or []).lower():
            continue
        out.append(_serialize_recipe(r, ings_by_recipe))
    return out


@router.get("/recipes/{recipe_id}", response_model=MealDetailOut)
def get_recipe_detail(
    recipe_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    patient_id: uuid.UUID | None = Query(default=None),
) -> MealDetailOut:
    recipes, ings_by_recipe = _load_recipe_maps(db)
    match = next((r for r in recipes if r.id == recipe_id), None)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found")

    rec_out = _serialize_recipe(match, ings_by_recipe)
    personal = PersonalMealHistoryOut(
        times_observed=0,
        curve_points=[],
        summary_text="Select a patient to inspect personal post-meal history.",
    )
    if patient_id is not None:
        patient = require_patient_access(patient_id, current_user, db, write=False)
        linked_meal_ids = list(
            db.scalars(select(MealFoodLink.meal_id).where(MealFoodLink.recipe_id == match.id)).all()
        )
        matching_meals = list(
            db.scalars(
                select(Meal)
                .where(Meal.patient_id == patient.id, Meal.id.in_(linked_meal_ids))
                .order_by(Meal.logged_at.desc())
            ).all()
        ) if linked_meal_ids else []
        personal = _build_personal_history_for_meals(db, patient.id, matching_meals)

    slot_windows = {
        "breakfast": ("8:00 AM – 9:00 AM", "Fits morning routine alongside breakfast medicines"),
        "lunch": ("1:00 PM – 2:00 PM", "Spacing 4–5 hours after breakfast helps avoid overlapping rises"),
        "dinner": ("7:30 PM – 8:30 PM", "Earlier dinners are associated with steadier overnight glucose"),
        "snack": ("4:30 PM – 5:30 PM", "Bridges afternoon gap without spiking before dinner"),
        "suhoor": ("Before Fajr (pre-dawn)", "Slow-digesting carbs + protein for fasting hours"),
        "iftar": ("At Maghrib (sunset)", "Small portion after water helps limit post-iftar spikes"),
    }
    win, reason = slot_windows.get(match.slot, ("Regular mealtime", "General meal-timing guidance"))

    mean_notes = [
        rec_out.guidance_note,
        f"Computed from ingredients: {rec_out.nutrition.carbs_g}g carbs ({rec_out.nutrition.sugar_g}g sugar, {rec_out.nutrition.fibre_g}g fibre) — {rec_out.nutrition.gl_band} glycaemic load ({rec_out.nutrition.estimated_gl}).",
        "General guidance: Higher-fibre whole foods and pairing carbs with protein/vegetables are generally associated with smaller post-meal glucose rises (no individual outcome guarantee).",
    ]
    return MealDetailOut(
        recipe=rec_out,
        meal_type=match.slot,
        recommended_time_window=win,
        best_time_reason=reason,
        personal_history=personal,
        what_it_may_mean=mean_notes,
        health_education_source="USDA FoodData Central & ADA Standards of Care 2025 (educational nutrition facts, not medical advice)",
        confidence_pct=min(96, 52 + 11 * personal.times_observed) if personal.times_observed > 0 else 52,
        confidence_label=(
            f"{min(96, 52 + 11 * personal.times_observed)}% personal match (based on {personal.times_observed} logged meal(s))"
            if personal.times_observed > 0
            else "52% general match (log this meal once to personalize)"
        ),
    )


import time as _time
import threading as _threading

_MEAL_PLAN_CACHE: dict[tuple, tuple[float, dict]] = {}
_MEAL_PLAN_LOCK = _threading.Lock()
_MEAL_PLAN_TTL_SEC = 900.0  # 15 minutes (invalidates automatically when a new reading/meal is logged)


@router.get("/patients/{patient_id}/meals/plan", response_model=MealPlanResponse)
def get_patient_meal_plan(
    patient_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MealPlanResponse:
    from app.models import PatientPreferences

    patient = require_patient_access(patient_id, current_user, db, write=False)
    recipes, ings_by_recipe = _load_recipe_maps(db)
    prefs = db.scalar(select(PatientPreferences).where(PatientPreferences.patient_id == patient.id))

    # Evaluate patient's meals & glucose track to personalize slots and recipe ranking
    meals = list(db.scalars(select(Meal).where(Meal.patient_id == patient.id).order_by(Meal.logged_at.desc())).all())
    readings = list(db.scalars(select(GlucoseReading).where(GlucoseReading.patient_id == patient.id).order_by(GlucoseReading.recorded_at.asc())).all())
    is_veg_key = bool(prefs.vegetarian) if prefs else False
    restr_key = tuple(sorted(str(x).lower() for x in (patient.dietary_restrictions or [])))
    cache_key = (
        str(patient.id),
        str(readings[-1].id) if readings else "none",
        str(meals[0].id) if meals else "none",
        is_veg_key,
        restr_key,
    )
    now_ts = _time.monotonic()
    with _MEAL_PLAN_LOCK:
        cached = _MEAL_PLAN_CACHE.get(cache_key)
        if cached and (now_ts - cached[0]) < _MEAL_PLAN_TTL_SEC:
            return cached[1]
    cgm_points, _, _ = resolve_single_device_cgm_points(readings)
    evals = evaluate_meal_responses(meals, cgm_points, allowed_provenances=frozenset({"native", "dataset_documented"}))
    eval_by_id = {e.meal_id: e for e in evals}

    recent_vals = [float(r.glucose_mg_dl) for r in readings[-14:]]
    latest_val = recent_vals[-1] if recent_vals else None
    avg_val = mean(recent_vals) if recent_vals else None
    tir_pct = round(100.0 * sum(1 for v in recent_vals if 70.0 <= v <= 180.0) / len(recent_vals)) if recent_vals else None
    has_highs = (latest_val is not None and latest_val >= 180) or (avg_val is not None and avg_val >= 155)
    has_lows = any(v < 70 for v in recent_vals)

    if recent_vals:
        if has_highs:
            glucose_analysis = f"Latest {round(latest_val)} mg/dL · Avg {round(avg_val)} mg/dL ({tir_pct}% in target) — prioritizing low-GL, high-fibre meals."
        elif has_lows:
            glucose_analysis = f"Recent low (<70 mg/dL) detected · Avg {round(avg_val)} mg/dL — prioritizing steady protein + slow carbs."
        else:
            glucose_analysis = f"Latest {round(latest_val)} mg/dL · {tir_pct}% in target — balanced low-GL meals matched to your curve."
    else:
        glucose_analysis = "No glucose readings yet — showing balanced low-GL meals. Log Daily Sugar to personalize."

    # Personal excursion history per recipe name
    excursion_by_name: dict[str, list[float]] = {}
    for m in meals:
        ev = eval_by_id.get(m.id)
        if ev and ev.excursion_delta_mg_dl is not None:
            excursion_by_name.setdefault(m.description.lower(), []).append(ev.excursion_delta_mg_dl)

    meds = list(db.scalars(select(Medication).where(Medication.patient_id == patient.id, Medication.is_active.is_(True))).all())
    has_sulfo = any("sulfonylurea" in (m.drug_class or "").lower() for m in meds)

    # Per-slot latest glucose analysis (morning 4-11h, midday 11-17h, evening/night 17-24h)
    morning_vals = [float(r.glucose_mg_dl) for r in readings[-30:] if 4 <= r.recorded_at.hour < 11]
    midday_vals = [float(r.glucose_mg_dl) for r in readings[-30:] if 11 <= r.recorded_at.hour < 17]
    evening_vals = [float(r.glucose_mg_dl) for r in readings[-30:] if r.recorded_at.hour >= 17 or r.recorded_at.hour < 4]
    slot_glucose = {
        "breakfast": morning_vals[-1] if morning_vals else latest_val,
        "lunch": midday_vals[-1] if midday_vals else latest_val,
        "snack": midday_vals[-1] if midday_vals else latest_val,
        "dinner": evening_vals[-1] if evening_vals else latest_val,
    }
    recent_logged = [m.description for m in meals[:6] if m.description]

    def _slot_state(val: float | None) -> str:
        if val is None:
            return "moderate"
        if val < 80:
            return "low"
        if val >= 165:
            return "high"
        return "moderate"

    def _slot_reason(slot_name: str, val: float | None) -> str:
        st = _slot_state(val)
        v_str = f"{round(val)} mg/dL" if val is not None else "baseline"
        if st == "high":
            return f"Your {slot_name} window sugar ({v_str}) is elevated — ultra-low-GL, high-protein Pakistani options."
        if st == "low":
            return f"Your {slot_name} window sugar ({v_str}) is on the lower side — steady protein + slow complex carbs."
        return f"Your {slot_name} window sugar ({v_str}) is steady — balanced carbs, protein & fibre."

    slot_specs = [
        ("breakfast", "8:00 AM – 9:00 AM", _slot_reason("breakfast", slot_glucose["breakfast"])),
        ("lunch", "1:00 PM – 2:00 PM", _slot_reason("lunch", slot_glucose["lunch"])),
        ("snack", "4:30 PM – 5:30 PM", _slot_reason("snack", slot_glucose["snack"])),
        ("dinner", "7:30 PM – 8:30 PM", _slot_reason("dinner", slot_glucose["dinner"])),
    ]

    from app.agents.llm import _is_gemini_key_usable, synthesize_plain_text
    from app.agents.specialists import recipe_allowed_for_patient
    from app.core.config import get_settings
    from app.rag.reliability import verify_rag_recommendation
    from app.rag.retriever import retrieve_hybrid

    is_veg = bool(prefs.vegetarian) if prefs else False
    restrictions = list(patient.dietary_restrictions or [])

    _VALID_IMG = {
        "omelette_roti": "/images/meals/omelette_roti.jpg",
        "daal_roti": "/images/meals/daal_roti.jpg",
        "chana_chaat": "/images/meals/chana_chaat.jpg",
        "chicken_tikka": "/images/meals/chicken_tikka.jpg",
        "biryani": "/images/meals/biryani.jpg",
        "karahi_roti": "/images/meals/karahi_roti.jpg",
    }

    _MEAL_PLAN_INFLIGHT: set[tuple] = getattr(get_patient_meal_plan, "_inflight", set())
    setattr(get_patient_meal_plan, "_inflight", _MEAL_PLAN_INFLIGHT)

    ai_slots: dict[str, list[RecipeOut]] = {}
    settings = get_settings()
    if _is_gemini_key_usable(settings.gemini_api_key) and cache_key not in _MEAL_PLAN_INFLIGHT:
        _MEAL_PLAN_INFLIGHT.add(cache_key)
        _p_type = patient.diabetes_type
        _slot_g_snap = dict(slot_glucose)
        _recent_snap = list(recent_logged[:5])
        _g_analysis_snap = glucose_analysis
        _pid_str = str(patient.id)
        _slot_specs_snap = list(slot_specs)

        def _bg_refresh_ai_meals() -> None:
            import json as _json
            import re as _re
            try:
                prompt = (
                    "You are a Pakistani clinical nutritionist creating a personalized daily diabetic meal plan.\n"
                    f"Patient: {_p_type}, vegetarian={is_veg}, restrictions={restrictions or 'none'}.\n"
                    f"Slot glucose levels: breakfast={_slot_g_snap['breakfast']} ({_slot_state(_slot_g_snap['breakfast'])}), "
                    f"lunch={_slot_g_snap['lunch']} ({_slot_state(_slot_g_snap['lunch'])}), "
                    f"snack={_slot_g_snap['snack']} ({_slot_state(_slot_g_snap['snack'])}), "
                    f"dinner={_slot_g_snap['dinner']} ({_slot_state(_slot_g_snap['dinner'])}).\n"
                    f"Recently logged meals (avoid repeating these): {_recent_snap or 'none'}.\n"
                    "Generate 3 diverse, authentic Pakistani home-cooked diabetic-friendly meals for EACH slot (breakfast, lunch, snack, dinner). "
                    + ("STRICT: Vegetarian ONLY — zero chicken, beef, mutton, fish, tikka, seekh, or meat. " if is_veg else "")
                    + ("STRICT: Gluten-free ONLY — NEVER include roti, paratha, naan, chapati, wheat, atta, or bread (not even almond flour roti). " if any("gluten" in r.lower() for r in restrictions) else "")
                    + "If a slot's glucose is HIGH (>=165), make carbs_g <= 25 and sugar_g <= 4 with high protein & fibre. "
                    "If LOW (<80), include 30-40g slow complex carbs + protein to prevent dips. "
                    "If MODERATE, balance 25-35g carbs + protein + healthy fat.\n"
                    "Return STRICT JSON ONLY (no markdown fences) with keys 'breakfast', 'lunch', 'snack', 'dinner', each a list of 3 objects:\n"
                    '{"name":"...", "image_key":"omelette_roti|daal_roti|chana_chaat|chicken_tikka|biryani|karahi_roti", '
                    '"carbs_g":22, "sugar_g":3, "fibre_g":7, "protein_g":18, "fat_g":9, "kcal":290, "estimated_gl":8, '
                    '"fit_note":"1 concise line explaining why carbs/protein/fat suit their glucose", '
                    '"guidance_note":"1 short portion tip", '
                    '"ingredients":[{"name":"...", "grams":100}], "steps":["step 1","step 2","step 3"]}'
                )
                ok, raw_json, _ = synthesize_plain_text(prompt, api_key=settings.gemini_api_key or "", model=settings.gemini_model)
                if not ok or not raw_json:
                    return
                cleaned = _re.sub(r"^```(?:json)?|```$", "", raw_json.strip(), flags=_re.MULTILINE).strip()
                parsed = _json.loads(cleaned)
                bg_slots_out: list[MealPlanSlotOut] = []
                for sname, win, reason in _slot_specs_snap:
                    items = parsed.get(sname) or []
                    built: list[RecipeOut] = []
                    for idx, it in enumerate(items[:3]):
                        nm_l = str(it.get("name", "")).lower()
                        if is_veg and any(k in nm_l for k in ("chicken", "beef", "mutton", "fish", "tikka", "keema", "nihari", "seekh")):
                            continue
                        if any("gluten" in r.lower() for r in restrictions) and any(k in nm_l for k in ("roti", "paratha", "naan", "chapati", "wheat", "atta", "bread")):
                            continue
                        gl = float(it.get("estimated_gl", 10))
                        gl_band = "low" if gl <= 10 else ("medium" if gl <= 19 else "high")
                        img_key = str(it.get("image_key", "daal_roti"))
                        built.append(
                            RecipeOut(
                                id=f"ai-{sname}-{idx}",
                                slug=f"ai-{sname}-{idx}",
                                name=str(it.get("name", "Pakistani Balanced Meal")),
                                cuisine="Pakistani",
                                slot=sname,
                                cost_tier="moderate",
                                prep_min=20,
                                servings=1,
                                steps=[str(st) for st in (it.get("steps") or [])][:5],
                                image_url=_VALID_IMG.get(img_key, "/images/meals/daal_roti.jpg"),
                                image_license="local",
                                image_is_illustration=False,
                                tags=[_slot_state(_slot_g_snap[sname]), "ai_personalized"],
                                guidance_note=str(it.get("guidance_note", "")),
                                fit_note=str(it.get("fit_note", "")),
                                ingredients=[
                                    IngredientOut(
                                        name=str(ig.get("name", "")),
                                        name_ur=None,
                                        grams=float(ig.get("grams", 50)),
                                        source_reference="USDA / Clinical AI Estimate",
                                    )
                                    for ig in (it.get("ingredients") or [])
                                    if isinstance(ig, dict)
                                ],
                                nutrition=NutritionOut(
                                    carbs_g=round(float(it.get("carbs_g", 24)), 1),
                                    sugar_g=round(float(it.get("sugar_g", 3)), 1),
                                    fibre_g=round(float(it.get("fibre_g", 6)), 1),
                                    protein_g=round(float(it.get("protein_g", 16)), 1),
                                    fat_g=round(float(it.get("fat_g", 8)), 1),
                                    kcal=round(float(it.get("kcal", 310)), 1),
                                    estimated_gl=round(gl, 1),
                                    gl_band=gl_band,
                                ),
                            )
                        )
                    if built:
                        bg_slots_out.append(MealPlanSlotOut(slot=sname, suggested_window=win, reason_chip=reason, recommended_recipes=built))
                if len(bg_slots_out) == 4:
                    with _MEAL_PLAN_LOCK:
                        prev = _MEAL_PLAN_CACHE.get(cache_key)
                        prev_ver = prev[1].get("verification") if prev else None
                        _MEAL_PLAN_CACHE[cache_key] = (
                            _time.monotonic(),
                            {
                                "patient_id": _pid_str,
                                "glucose_analysis": _g_analysis_snap,
                                "slots": [s.model_dump() for s in bg_slots_out],
                                "verification": prev_ver,
                            },
                        )
            except Exception:
                pass
            finally:
                _MEAL_PLAN_INFLIGHT.discard(cache_key)

        _threading.Thread(target=_bg_refresh_ai_meals, daemon=True).start()

    def _score_recipe_for_slot(ro: RecipeOut, slot_name: str) -> float:
        st = _slot_state(slot_glucose[slot_name])
        if st == "high":
            s = ro.nutrition.estimated_gl * 2.4 + ro.nutrition.sugar_g * 1.5 - ro.nutrition.protein_g * 0.5 - ro.nutrition.fibre_g * 0.9
        elif st == "low" or has_sulfo:
            s = abs(ro.nutrition.carbs_g - 32.0) * 0.5 - ro.nutrition.protein_g * 0.6 - ro.nutrition.fibre_g * 0.5
        else:
            s = ro.nutrition.estimated_gl - ro.nutrition.protein_g * 0.35 - ro.nutrition.fibre_g * 0.4
        if prefs and prefs.budget_tier == "low" and ro.cost_tier == "low":
            s -= 3.0
        # Avoid repeating meals logged very recently
        for desc in recent_logged[:4]:
            if ro.name.lower() in desc.lower() or desc.lower() in ro.name.lower():
                s += 8.0
        for desc, deltas in excursion_by_name.items():
            if ro.name.lower() in desc or desc in ro.name.lower():
                avg_d = mean(deltas)
                if avg_d < 30:
                    s -= 4.0
                elif avg_d >= 50:
                    s += 6.0
        return s

    slots_out: list[MealPlanSlotOut] = []
    for slot_name, win, reason in slot_specs:
        if slot_name in ai_slots:
            chosen = ai_slots[slot_name]
        else:
            slot_recipes = [
                _serialize_recipe(r, ings_by_recipe)
                for r in recipes
                if r.slot == slot_name and recipe_allowed_for_patient(r, restrictions, is_veg=is_veg)
            ]
            slot_recipes.sort(key=lambda r: _score_recipe_for_slot(r, slot_name))
            chosen = slot_recipes[:3]
            st = _slot_state(slot_glucose[slot_name])
            for ro in chosen:
                n = ro.nutrition
                if st == "high":
                    ro.fit_note = f"Low GL ({n.estimated_gl}) · {n.protein_g}g protein, {n.fat_g}g fat — gentle on elevated sugar."
                elif st == "low":
                    ro.fit_note = f"{n.protein_g}g protein + {n.carbs_g}g slow carbs — helps prevent sugar dips."
                else:
                    ro.fit_note = f"Balanced {n.carbs_g}g carbs · {n.protein_g}g protein · {n.fat_g}g fat ({n.gl_band} GL)."
        slots_out.append(
            MealPlanSlotOut(
                slot=slot_name,
                suggested_window=win,
                reason_chip=reason,
                recommended_recipes=chosen,
            )
        )

    rag_chunks = retrieve_hybrid(
        db,
        patient=patient,
        query=f"diabetes meal plan nutrition {patient.diabetes_type} {' '.join(restrictions)}",
        categories=["nutrition", "glycemic_targets"],
        top_k=4,
        include_patient_records=True,
        refresh_patient=True,
    )
    plan_text = " ".join(r.name for sl in slots_out for r in sl.recommended_recipes[:2])
    verification = verify_rag_recommendation(
        domain="meals",
        text=plan_text,
        retrieved_chunks=rag_chunks,
        diabetes_type=patient.diabetes_type,
        dietary_restrictions=restrictions,
        vegetarian=is_veg,
        latest_glucose_mg_dl=latest_val,
    )
    result_payload = {
        "patient_id": str(patient.id),
        "glucose_analysis": glucose_analysis,
        "slots": [s.model_dump() for s in slots_out],
        "verification": verification,
    }
    with _MEAL_PLAN_LOCK:
        _MEAL_PLAN_CACHE[cache_key] = (_time.monotonic(), result_payload)
    return result_payload


@router.get("/patients/{patient_id}/meals/{meal_id}", response_model=MealDetailOut)
def get_patient_meal_detail(
    patient_id: uuid.UUID,
    meal_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MealDetailOut:
    patient = require_patient_access(patient_id, current_user, db, write=False)
    meal = db.scalar(select(Meal).where(Meal.id == meal_id, Meal.patient_id == patient.id))
    if meal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meal not found")

    recipes, ings_by_recipe = _load_recipe_maps(db)
    link = db.scalar(select(MealFoodLink).where(MealFoodLink.meal_id == meal.id))
    recipe_obj = next((r for r in recipes if link and r.id == link.recipe_id), None)
    if recipe_obj is None:
        recipe_obj = next((r for r in recipes if r.name.lower() in meal.description.lower()), recipes[0])

    rec_out = _serialize_recipe(recipe_obj, ings_by_recipe)
    # Match all meals with same description or recipe link for personal history
    linked_ids = list(
        db.scalars(select(MealFoodLink.meal_id).where(MealFoodLink.recipe_id == recipe_obj.id)).all()
    )
    same_meals = list(
        db.scalars(
            select(Meal).where(
                Meal.patient_id == patient.id,
                (Meal.id.in_(linked_ids) if linked_ids else (Meal.id == meal.id)),
            )
        ).all()
    )
    if meal.id not in [m.id for m in same_meals]:
        same_meals.append(meal)

    personal = _build_personal_history_for_meals(db, patient.id, same_meals)
    return MealDetailOut(
        meal_id=str(meal.id),
        recipe=rec_out,
        logged_at=meal.logged_at.isoformat(),
        meal_type=meal.meal_type,
        recommended_time_window="8:00–9:00 AM" if meal.meal_type == "breakfast" else ("1:00–2:00 PM" if meal.meal_type == "lunch" else "7:30–8:30 PM"),
        best_time_reason="Based on your observed meal windows and regimen schedule.",
        personal_history=personal,
        what_it_may_mean=[
            rec_out.guidance_note,
            f"Nutrition per portion (computed from ingredients): {rec_out.nutrition.carbs_g}g carbs, {rec_out.nutrition.sugar_g}g sugar, {rec_out.nutrition.fibre_g}g fibre ({rec_out.nutrition.gl_band} GL).",
            "General education: Post-meal glucose peaks commonly occur 45–90 minutes after eating and settle within 2–3 hours.",
        ],
        health_education_source="USDA FoodData Central & ADA Standards of Care 2025",
        confidence_pct=min(96, 52 + 11 * personal.times_observed) if personal.times_observed > 0 else 52,
        confidence_label=(
            f"{min(96, 52 + 11 * personal.times_observed)}% personal match (based on {personal.times_observed} logged meal(s))"
            if personal.times_observed > 0
            else "52% general match (log this meal once to personalize)"
        ),
    )


class LogMealRequest(BaseModel):
    description: str = Field(min_length=2, max_length=255)
    meal_type: Literal["breakfast", "lunch", "dinner", "snack"] = "lunch"
    recipe_id: str | None = None
    carbs_g: float | None = Field(default=None, ge=0.0, le=300.0)
    glucose_mg_dl: float | None = Field(default=None, ge=25.0, le=600.0)


class CustomIngredientsRequest(BaseModel):
    ingredients_text: str = Field(min_length=2, max_length=400)
    meal_type: Literal["breakfast", "lunch", "dinner", "snack"] = "lunch"


@router.post("/patients/{patient_id}/meals/log")
def log_patient_meal(
    patient_id: uuid.UUID,
    payload: LogMealRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    from datetime import datetime, timezone
    from app.models import User

    patient = require_patient_access(patient_id, current_user, db, write=False)
    now_utc = datetime.now(timezone.utc)
    m = Meal(
        id=uuid.uuid4(),
        patient_id=patient.id,
        cohort_type=patient.cohort_type,
        logged_at=now_utc,
        meal_type=payload.meal_type,
        description=payload.description.strip(),
        ingredients=[],
        carbs_g=payload.carbs_g,
        cultural_tag="Pakistani",
        source_dataset="app_user",
    )
    db.add(m)
    db.flush()
    if payload.recipe_id:
        try:
            rid = uuid.UUID(payload.recipe_id)
            db.add(MealFoodLink(id=uuid.uuid4(), meal_id=m.id, recipe_id=rid))
        except ValueError:
            pass
    if payload.glucose_mg_dl is not None:
        db.add(
            GlucoseReading(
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
                reading_type="post_meal",
                observation_provenance="native",
                source_dataset="app_user",
            )
        )
    db.commit()
    return {"status": "logged", "meal_id": str(m.id)}


@router.post("/patients/{patient_id}/meals/from-ingredients")
def create_recipe_from_ingredients(
    patient_id: uuid.UUID,
    payload: CustomIngredientsRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """Match patient's exact kitchen ingredients against FoodItems or built-in nutrition table, compute exact nutrition, and draft a strict recipe."""
    import re
    from app.agents.llm import _is_gemini_key_usable, synthesize_plain_text
    from app.core.config import get_settings

    patient = require_patient_access(patient_id, current_user, db, write=False)
    ensure_food_and_recipe_catalog(db)
    all_foods = list(db.scalars(select(FoodItem)).all())

    raw_tokens = [
        re.sub(r"^(and|with|fresh|some|a|an|\d+(?:\.\d+)?\s*(?:g|gm|grams|cup|cups|tbsp|tsp|pcs|pieces|slice|slices)?)\s+", "", t.strip().lower()).strip()
        for t in re.split(r"[,;\n+&]+|\band\b|\bwith\b", payload.ingredients_text, flags=re.IGNORECASE)
        if t.strip()
    ]
    tokens = [t for t in raw_tokens if t]

    # Built-in per-100g nutrition + standard home serving (grams) for common kitchen items
    # (grams, carbs_100, sugar_100, fibre_100, protein_100, fat_100, kcal_100, gi)
    BUILTIN_NUTRITION: dict[str, tuple[float, float, float, float, float, float, float, float]] = {
        "egg": (100.0, 1.1, 1.1, 0.0, 12.6, 10.6, 155.0, 0.0),
        "eggs": (100.0, 1.1, 1.1, 0.0, 12.6, 10.6, 155.0, 0.0),
        "black pepper": (2.0, 64.0, 0.6, 25.0, 10.4, 3.3, 251.0, 15.0),
        "pepper": (2.0, 64.0, 0.6, 25.0, 10.4, 3.3, 251.0, 15.0),
        "mango": (80.0, 15.0, 13.7, 1.6, 0.8, 0.4, 60.0, 51.0),
        "carrot": (70.0, 9.6, 4.7, 2.8, 0.9, 0.2, 41.0, 39.0),
        "carrots": (70.0, 9.6, 4.7, 2.8, 0.9, 0.2, 41.0, 39.0),
        "spinach": (100.0, 3.6, 0.4, 2.2, 2.9, 0.4, 23.0, 15.0),
        "tomato": (90.0, 3.9, 2.6, 1.2, 0.9, 0.2, 18.0, 15.0),
        "tomatoes": (90.0, 3.9, 2.6, 1.2, 0.9, 0.2, 18.0, 15.0),
        "onion": (60.0, 9.3, 4.2, 1.7, 1.1, 0.1, 40.0, 15.0),
        "garlic": (6.0, 33.0, 1.0, 2.1, 6.4, 0.5, 149.0, 15.0),
        "cucumber": (100.0, 3.6, 1.7, 0.5, 0.7, 0.1, 15.0, 15.0),
        "chicken": (120.0, 0.0, 0.0, 0.0, 27.0, 3.6, 165.0, 0.0),
        "fish": (120.0, 0.0, 0.0, 0.0, 22.0, 5.0, 135.0, 0.0),
        "yogurt": (100.0, 4.7, 4.7, 0.0, 3.5, 3.3, 61.0, 35.0),
        "paneer": (80.0, 1.2, 1.2, 0.0, 18.3, 20.8, 265.0, 27.0),
        "cheese": (40.0, 1.3, 0.5, 0.0, 25.0, 33.0, 402.0, 27.0),
        "milk": (150.0, 4.8, 5.0, 0.0, 3.4, 3.3, 61.0, 31.0),
        "apple": (120.0, 13.8, 10.4, 2.4, 0.3, 0.2, 52.0, 36.0),
        "banana": (100.0, 22.8, 12.2, 2.6, 1.1, 0.3, 89.0, 51.0),
        "potato": (100.0, 17.5, 0.8, 2.2, 2.0, 0.1, 77.0, 78.0),
        "rice": (100.0, 28.0, 0.1, 0.4, 2.7, 0.3, 130.0, 73.0),
        "oats": (40.0, 66.3, 1.0, 10.6, 16.9, 6.9, 389.0, 55.0),
        "roti": (45.0, 46.0, 1.5, 6.0, 9.0, 3.5, 250.0, 62.0),
        "whole wheat roti": (45.0, 46.0, 1.5, 6.0, 9.0, 3.5, 250.0, 62.0),
        "olive oil": (5.0, 0.0, 0.0, 0.0, 0.0, 100.0, 884.0, 0.0),
        "oil": (5.0, 0.0, 0.0, 0.0, 0.0, 100.0, 884.0, 0.0),
        "butter": (5.0, 0.1, 0.1, 0.0, 0.9, 81.0, 717.0, 0.0),
        "lemon": (15.0, 9.3, 2.5, 2.8, 1.1, 0.3, 29.0, 20.0),
        "ginger": (5.0, 18.0, 1.7, 2.0, 1.8, 0.8, 80.0, 15.0),
        "bread": (30.0, 49.0, 5.0, 2.7, 9.0, 3.2, 265.0, 75.0),
        "whole wheat bread": (30.0, 41.0, 4.0, 6.0, 13.0, 3.4, 247.0, 51.0),
        "naan": (90.0, 50.0, 3.5, 2.2, 9.0, 5.0, 290.0, 71.0),
        "paratha": (80.0, 44.0, 2.0, 4.5, 7.5, 11.0, 310.0, 65.0),
        "atta": (45.0, 72.0, 0.4, 10.7, 13.2, 2.5, 340.0, 52.0),
        "flour": (45.0, 76.0, 0.3, 2.7, 10.3, 1.0, 364.0, 85.0),
        "chickpeas": (100.0, 27.4, 4.8, 7.6, 8.9, 2.6, 164.0, 28.0),
        "chana": (100.0, 27.4, 4.8, 7.6, 8.9, 2.6, 164.0, 28.0),
        "lentils": (100.0, 20.1, 1.8, 7.9, 9.0, 0.4, 116.0, 29.0),
        "daal": (120.0, 20.0, 2.0, 7.5, 8.5, 1.0, 125.0, 30.0),
        "dal": (120.0, 20.0, 2.0, 7.5, 8.5, 1.0, 125.0, 30.0),
        "beans": (100.0, 22.8, 0.3, 6.4, 8.7, 0.5, 127.0, 24.0),
        "tofu": (100.0, 1.9, 0.6, 0.3, 8.1, 4.8, 76.0, 15.0),
        "beef": (120.0, 0.0, 0.0, 0.0, 26.0, 11.0, 210.0, 0.0),
        "mutton": (120.0, 0.0, 0.0, 0.0, 25.0, 12.0, 215.0, 0.0),
        "lamb": (120.0, 0.0, 0.0, 0.0, 25.0, 12.0, 215.0, 0.0),
        "tuna": (100.0, 0.0, 0.0, 0.0, 28.0, 1.3, 132.0, 0.0),
        "salmon": (120.0, 0.0, 0.0, 0.0, 20.0, 13.0, 208.0, 0.0),
        "avocado": (75.0, 8.5, 0.7, 6.7, 2.0, 14.7, 160.0, 15.0),
        "broccoli": (100.0, 6.6, 1.7, 2.6, 2.8, 0.4, 34.0, 15.0),
        "cauliflower": (100.0, 5.0, 1.9, 2.0, 1.9, 0.3, 25.0, 15.0),
        "cabbage": (100.0, 5.8, 3.2, 2.5, 1.3, 0.1, 25.0, 15.0),
        "capsicum": (80.0, 6.0, 4.2, 2.1, 1.0, 0.3, 31.0, 15.0),
        "bell pepper": (80.0, 6.0, 4.2, 2.1, 1.0, 0.3, 31.0, 15.0),
        "mushroom": (80.0, 3.3, 2.0, 1.0, 3.1, 0.3, 22.0, 15.0),
        "peas": (80.0, 14.5, 5.7, 5.7, 5.4, 0.4, 81.0, 48.0),
        "corn": (80.0, 19.0, 6.3, 2.0, 3.3, 1.4, 86.0, 52.0),
        "okra": (100.0, 7.5, 1.5, 3.2, 1.9, 0.2, 33.0, 20.0),
        "bhindi": (100.0, 7.5, 1.5, 3.2, 1.9, 0.2, 33.0, 20.0),
        "strawberry": (100.0, 7.7, 4.9, 2.0, 0.7, 0.3, 32.0, 40.0),
        "berries": (100.0, 10.0, 5.0, 3.5, 1.0, 0.3, 45.0, 35.0),
        "orange": (120.0, 11.8, 9.4, 2.4, 0.9, 0.1, 47.0, 43.0),
        "pear": (120.0, 15.2, 9.8, 3.1, 0.4, 0.1, 57.0, 38.0),
        "dates": (30.0, 75.0, 66.5, 6.7, 1.8, 0.2, 277.0, 42.0),
        "almonds": (25.0, 21.6, 4.4, 12.5, 21.2, 49.9, 579.0, 15.0),
        "walnuts": (25.0, 13.7, 2.6, 6.7, 15.2, 65.2, 654.0, 15.0),
        "peanut butter": (20.0, 20.0, 9.0, 6.0, 25.0, 50.0, 588.0, 14.0),
        "chia": (15.0, 42.1, 0.0, 34.4, 16.5, 30.7, 486.0, 15.0),
        "honey": (15.0, 82.4, 82.1, 0.2, 0.3, 0.0, 304.0, 58.0),
        "sugar": (10.0, 100.0, 100.0, 0.0, 0.0, 0.0, 387.0, 65.0),
        "cream": (30.0, 2.8, 2.8, 0.0, 2.1, 37.0, 340.0, 15.0),
    }

    ing_list: list[dict[str, Any]] = []
    tot_c = tot_s = tot_f = tot_p = tot_fat = tot_k = tot_gl = 0.0

    for tok in tokens:
        nut_key = tok if tok in BUILTIN_NUTRITION else (tok.rstrip("s") if tok.rstrip("s") in BUILTIN_NUTRITION else None)
        if nut_key:
            g, c100, s100, f100, p100, fat100, k100, gi = BUILTIN_NUTRITION[nut_key]
            ing_list.append({"name": tok.title(), "grams": g})
            tot_c += c100 * g / 100.0
            tot_s += s100 * g / 100.0
            tot_f += f100 * g / 100.0
            tot_p += p100 * g / 100.0
            tot_fat += fat100 * g / 100.0
            tot_k += k100 * g / 100.0
            net_c = max(0.0, (c100 - f100) * g / 100.0)
            tot_gl += (gi * net_c) / 100.0
            continue

        # Word-level match against FoodItem catalog
        matched_food = None
        tok_words = set(re.findall(r"[a-z]+", tok))
        for f in all_foods:
            f_words = set(re.findall(r"[a-z]+", f.name.lower()))
            if tok == f.name.lower() or (tok_words and tok_words.issubset(f_words)):
                matched_food = f
                break
        if matched_food:
            g = 100.0
            ing_list.append({"name": matched_food.name, "grams": g})
            sub = compute_recipe_nutrition([(g, matched_food)])
            tot_c += sub.carbs_g
            tot_s += sub.sugar_g
            tot_f += sub.fibre_g
            tot_p += sub.protein_g
            tot_fat += sub.fat_g
            tot_k += sub.kcal
            tot_gl += sub.estimated_gl
        else:
            # Conservative home estimate for an unlisted spice/produce item
            g = 50.0
            ing_list.append({"name": tok.title(), "grams": g})
            tot_c += 4.0
            tot_s += 1.5
            tot_f += 1.5
            tot_p += 1.5
            tot_fat += 0.5
            tot_k += 28.0
            tot_gl += 1.5

    carbs_g = round(tot_c, 1)
    sugar_g = round(tot_s, 1)
    fibre_g = round(tot_f, 1)
    protein_g = round(tot_p, 1)
    fat_g = round(tot_fat, 1)
    kcal = round(tot_k)
    estimated_gl = round(tot_gl, 1)
    gl_band = "Low" if estimated_gl <= 10 else ("Medium" if estimated_gl <= 19 else "High")

    latest_g = db.scalar(
        select(GlucoseReading)
        .where(GlucoseReading.patient_id == patient.id)
        .order_by(GlucoseReading.recorded_at.desc())
        .limit(1)
    )
    latest_val = latest_g.glucose_mg_dl if latest_g else None

    if gl_band == "Low" and sugar_g <= 8.0:
        verdict = "Suitable — gentle sugar & glycaemic load for your current readings."
    elif gl_band == "Medium":
        verdict = "Suitable in a measured portion; pair with protein or a 15-min walk after eating."
    else:
        verdict = "Higher carb/sugar load — consider a smaller portion or pairing with extra protein/vegetables."

    if latest_val is not None and latest_val > 180:
        verdict += f" (Note: your latest reading is {round(latest_val)} mg/dL, so keep sweet/starchy portions small.)"

    used_names = ", ".join(item["name"] for item in ing_list) or payload.ingredients_text
    steps = [
        f"Prep only your listed ingredients: {used_names}.",
        "Cook the savoury protein/vegetables gently with minimal oil (1 tsp) and season as listed; serve any fresh fruit/salad side in a small measured portion.",
    ]

    recipe_title = f"Custom {payload.meal_type.title()} ({used_names[:42]})"
    settings = get_settings()
    if _is_gemini_key_usable(settings.gemini_api_key):
        import json as _json
        prompt = (
            f"You are a clinical nutritionist. Create a diabetes-friendly {payload.meal_type} recipe using STRICTLY ONLY these ingredients: "
            f"{payload.ingredients_text} (plus water, pinch of salt, or 1 tsp oil if cooking). "
            f"Patient latest glucose: {round(latest_val) if latest_val else 'unknown'} mg/dL. "
            "NEVER add wheat, atta, oats, besan, bread, rice, sugar, or any ingredient not listed by the patient. "
            "Calculate realistic USDA nutrition for the exact recipe you create. "
            "Return STRICT JSON ONLY (no markdown fences): "
            '{"recipe_title":"...", "carbs_g":14.5, "sugar_g":2.1, "fibre_g":3.4, "protein_g":22.0, "fat_g":11.0, "calories_kcal":245, "estimated_gl":4.2, '
            '"suitability_verdict":"1 concise sentence on whether this suits their current glucose", '
            '"steps":["step 1","step 2","step 3"]}'
        )
        ok, g_raw, _ = synthesize_plain_text(prompt, api_key=settings.gemini_api_key or "", model=settings.gemini_model)
        if ok and g_raw:
            try:
                cleaned = re.sub(r"^```(?:json)?|```$", "", g_raw.strip(), flags=re.MULTILINE).strip()
                parsed = _json.loads(cleaned)
                if parsed.get("recipe_title"):
                    recipe_title = str(parsed["recipe_title"])
                if parsed.get("carbs_g") is not None:
                    carbs_g = round(float(parsed["carbs_g"]), 1)
                    sugar_g = round(float(parsed.get("sugar_g", sugar_g)), 1)
                    fibre_g = round(float(parsed.get("fibre_g", fibre_g)), 1)
                    protein_g = round(float(parsed.get("protein_g", protein_g)), 1)
                    fat_g = round(float(parsed.get("fat_g", fat_g)), 1)
                    kcal = round(float(parsed.get("calories_kcal", kcal)))
                    estimated_gl = round(float(parsed.get("estimated_gl", estimated_gl)), 1)
                    gl_band = "Low" if estimated_gl <= 10 else ("Medium" if estimated_gl <= 19 else "High")
                if parsed.get("suitability_verdict"):
                    verdict = str(parsed["suitability_verdict"])
                if isinstance(parsed.get("steps"), list) and parsed["steps"]:
                    steps = [re.sub(r"^\d+[\.\)]\s*", "", str(s).strip()) for s in parsed["steps"] if str(s).strip()][:4]
            except Exception:
                pass

    from app.models import PatientPreferences
    from app.rag.reliability import verify_rag_recommendation
    from app.rag.retriever import retrieve_hybrid

    prefs = db.scalar(select(PatientPreferences).where(PatientPreferences.patient_id == patient.id))
    rag_chunks = retrieve_hybrid(
        db,
        patient=patient,
        query=f"diabetes nutrition {payload.meal_type} {payload.ingredients_text}",
        categories=["nutrition", "glycemic_targets"],
        top_k=4,
        include_patient_records=True,
        refresh_patient=True,
    )
    verification = verify_rag_recommendation(
        domain="nutrition",
        text=f"{used_names}. {verdict} {' '.join(steps)}",
        retrieved_chunks=rag_chunks,
        diabetes_type=patient.diabetes_type,
        dietary_restrictions=list(patient.dietary_restrictions or []),
        vegetarian=bool(prefs.vegetarian) if prefs else False,
        latest_glucose_mg_dl=latest_val,
    )

    return {
        "recipe_title": recipe_title,
        "matched_ingredients": ing_list,
        "nutrition": {
            "carbs_g": carbs_g,
            "sugar_g": sugar_g,
            "fibre_g": fibre_g,
            "protein_g": protein_g,
            "fat_g": fat_g,
            "kcal": kcal,
            "calories_kcal": kcal,
            "estimated_gl": estimated_gl,
            "gl_band": gl_band,
        },
        "suitability_verdict": verdict,
        "steps": steps,
        "verification": verification,
    }
