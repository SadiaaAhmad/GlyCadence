"""Authoritative clinical, nutrition, exercise, Ramadan, and wellbeing knowledge corpus for RAG."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class KnowledgeDocument:
    source_id: str
    title: str
    organization: str
    url: str
    published_date: str
    category: str
    tags: tuple[str, ...]
    body: str


AUTHORITATIVE_DOCUMENTS: tuple[KnowledgeDocument, ...] = (
    KnowledgeDocument(
        source_id="ada-2025-glycemic-goals",
        title="ADA Standards of Care 2025 — Glycemic Goals and Hypoglycemia",
        organization="American Diabetes Association (ADA)",
        url="https://diabetesjournals.org/care/issue/48/Supplement_1",
        published_date="2025-01",
        category="glycemic_targets",
        tags=("glucose", "tir", "hypoglycemia", "hyperglycemia", "targets", "t1d", "t2d"),
        body=(
            "Standard glycemic targets for most nonpregnant adults with diabetes are Time in Range (70-180 mg/dL) "
            "of more than 70%, Time Below Range (<70 mg/dL) of less than 4%, and Level 2 hypoglycemia (<54 mg/dL) "
            "of less than 1%. Coefficient of variation (CV) below 36% indicates stable glucose variability.\n\n"
            "Hypoglycemia (<70 mg/dL) requires immediate treatment using the 15-15 rule: consume 15 grams of fast-acting "
            "carbohydrate (such as half a glass of fruit juice, 3-4 glucose tablets, or 1 tablespoon honey/sugar), wait "
            "15 minutes, and recheck blood glucose. Repeat if still below 70 mg/dL. Never delay treatment if shaky, "
            "sweaty, dizzy, or confused.\n\n"
            "Hyperglycemia (>=180 mg/dL, especially >=250 mg/dL) must NEVER be treated with fast sugar or sweet juice. "
            "Patients experiencing high glucose with dizziness, nausea, vomiting, or fruity breath should hydrate with "
            "plain water, avoid vigorous exercise, check ketones (especially in Type 1 diabetes or >=250 mg/dL), and "
            "contact a clinician or seek urgent medical care."
        ),
    ),
    KnowledgeDocument(
        source_id="ada-2025-pharma-t2d",
        title="ADA Standards of Care 2025 — Pharmacologic Approaches to Glycemic Treatment",
        organization="American Diabetes Association (ADA)",
        url="https://diabetesjournals.org/care/article/48/Supplement_1/S181",
        published_date="2025-01",
        category="medications",
        tags=("medications", "metformin", "sglt2", "glp1", "sulfonylurea", "dpp4", "insulin", "egfr", "kidney", "t2d", "t1d"),
        body=(
            "Metformin (Biguanide) is a common first-line oral agent for Type 2 diabetes that improves insulin sensitivity "
            "and lowers hepatic glucose output without causing hypoglycemia on its own. Taking metformin with meals reduces "
            "gastrointestinal upset. Renal safety: Metformin is contraindicated when eGFR is below 30 mL/min/1.73 m2 and "
            "should be reviewed carefully if eGFR is 30-45 mL/min/1.73 m2. Long-term use warrants periodic vitamin B12 checks.\n\n"
            "SGLT2 inhibitors (e.g., Empagliflozin, Dapagliflozin) lower glucose via urinary excretion and provide proven "
            "cardiorenal protection in Type 2 diabetes, especially in patients with chronic kidney disease or heart failure. "
            "Patients should stay hydrated and pause SGLT2 inhibitors during acute vomiting or dehydration (sick-day rules) "
            "after consulting their doctor.\n\n"
            "GLP-1 receptor agonists (e.g., Semaglutide, Liraglutide, Dulaglutide) slow gastric emptying, reduce post-meal "
            "excursions, support weight reduction, and carry low intrinsic hypoglycemia risk. DPP-4 inhibitors (e.g., Sitagliptin, "
            "Linagliptin) are weight-neutral with low hypoglycemia risk and modest post-meal lowering.\n\n"
            "Sulfonylureas (e.g., Gliclazide, Glimepiride) stimulate pancreatic insulin secretion and carry a significant "
            "hypoglycemia risk, especially when meals are delayed, skipped, or paired with exercise. Patients on sulfonylureas "
            "or insulin should always carry fast-acting sugar.\n\n"
            "Type 1 diabetes (T1D) always requires exogenous insulin therapy (basal-bolus or insulin pump); oral T2D agents "
            "alone cannot replace insulin in T1D. Basal insulin (e.g., Glargine, Degludec) provides steady 24-hour background "
            "coverage and requires monitoring fasting and overnight glucose to prevent nocturnal lows. Any medication start, "
            "stop, or dose adjustment requires a licensed physician prescription."
        ),
    ),
    KnowledgeDocument(
        source_id="ada-2025-nutrition-desi",
        title="ADA 2025 Nutrition Therapy & South Asian / Pakistani Glycaemic Load Guidance",
        organization="ADA & USDA FoodData Central",
        url="https://fdc.nal.usda.gov/",
        published_date="2025-01",
        category="nutrition",
        tags=("meals", "nutrition", "desi", "pakistani", "vegetarian", "gluten_free", "dairy_free", "low_sodium", "carbs", "fibre", "gl"),
        body=(
            "Individualized medical nutrition therapy emphasizes non-starchy vegetables (half the plate), lean protein "
            "(quarter plate), and high-fibre, lower-glycaemic-load carbohydrates (quarter plate). Soluble fibre from "
            "legumes (chana daal, masoor daal, lobia, chickpeas), oats, vegetables (bhindi, palak, karela, cucumber), "
            "and whole grains slows glucose absorption and flattens post-meal peaks.\n\n"
            "South Asian & Pakistani meal optimization: Pairing whole-wheat roti or brown basmati rice with protein and "
            "fibre (daal, grilled chicken tikka, fish, eggs, or paneer) reduces postprandial glucose excursion compared "
            "with refined naan, white rice alone, or sugary chai. Earlier dinners (2-3 hours before sleep) are associated "
            "with lower overnight and fasting glucose.\n\n"
            "Dietary restrictions & allergies: For vegetarian patients, prioritize eggs (if ovo-vegetarian), daal, chana, "
            "lobia, tofu, paneer, Greek yogurt/dahi, nuts, and seeds — never recommend meat, chicken, beef, mutton, or fish. "
            "For dairy-free / lactose-intolerant patients, avoid milk, dahi, raita, paneer, ghee, and butter; use olive oil "
            "and plant/egg/legume proteins. For gluten-free / celiac patients, avoid wheat roti, atta, paratha, naan, and "
            "semolina; use besan (chickpea flour) chilla, rice in measured portions with daal, millet (bajra), or corn. "
            "For nut allergies, exclude almonds, walnuts, peanuts, and pistachios."
        ),
    ),
    KnowledgeDocument(
        source_id="ada-2025-exercise",
        title="ADA Standards of Care 2025 — Physical Activity & Pre-Workout Safety",
        organization="American Diabetes Association (ADA)",
        url="https://diabetesjournals.org/care/article/48/Supplement_1/S86",
        published_date="2025-01",
        category="exercise",
        tags=("exercise", "activity", "walk", "strength", "hypoglycemia", "hyperglycemia", "t1d", "t2d", "seniors"),
        body=(
            "Adults with diabetes are advised to accumulate at least 150 minutes per week of moderate-to-vigorous aerobic "
            "activity spread over at least 3 days (no more than 2 consecutive days without activity), plus 2-3 non-consecutive "
            "sessions per week of resistance/strength training to improve muscle insulin sensitivity.\n\n"
            "Post-meal walking (10-20 minutes at a brisk or gentle pace starting 15-30 minutes after eating) significantly "
            "blunts post-meal glucose excursions. Breaking up prolonged sitting every 30 minutes with 3 minutes of light "
            "movement also improves daytime glucose stability.\n\n"
            "Pre-workout safety checks: If pre-exercise blood glucose is below 100 mg/dL (especially when using insulin or "
            "sulfonylureas), consume 15 grams of fast-acting carbohydrate and recheck before starting. If blood glucose is "
            "250 mg/dL or higher, avoid vigorous cardio; choose gentle seated mobility or stretching only, hydrate with plain "
            "water, and check ketones if Type 1 diabetes or feeling unwell. Older adults or patients with neuropathy/joint "
            "pain should prioritize low-impact chair squats, wall push-ups, balance work, and supportive footwear."
        ),
    ),
    KnowledgeDocument(
        source_id="idf-dar-2021-ramadan",
        title="IDF-DAR Practical Guidelines 2021 — Diabetes and Ramadan Fasting",
        organization="International Diabetes Federation & DAR International Alliance",
        url="https://www.daralliance.org/daralliance/idf-dar-practical-guidelines-2021/",
        published_date="2021-04",
        category="ramadan",
        tags=("ramadan", "fasting", "roza", "suhoor", "iftar", "risk", "hypoglycemia", "pregnancy", "kidney"),
        body=(
            "IDF-DAR risk stratification assesses fasting safety using diabetes type, insulin or sulfonylurea therapy, "
            "recent hypoglycemia episodes, renal function (eGFR <60), and pregnancy. Patients in moderate or high-risk "
            "categories must review medication timing and fasting safety with their physician 6-8 weeks before Ramadan.\n\n"
            "Mandatory Break-the-Fast Rules: Break the fast immediately if blood glucose drops below 70 mg/dL, rises above "
            "300 mg/dL, or if acute symptoms of hypoglycemia, dehydration, dizziness, or illness appear. Checking blood "
            "glucose with a fingerstick or CGM sensor does NOT break the fast.\n\n"
            "Suhoor & Iftar nutrition: Delay Suhoor as close to Fajr as possible and include slow-digesting complex carbs, "
            "high fibre, and protein (e.g., whole-grain dalia, oats, besan chilla, eggs, lentils, or dahi if dairy-tolerant) "
            "plus generous plain water. Break Iftar with water and 1 small date, followed by lean protein and salad/legumes "
            "rather than deep-fried pakoras, samosas, or sugary sharbat. Always respect vegetarian and allergy restrictions."
        ),
    ),
    KnowledgeDocument(
        source_id="ada-2025-psychosocial",
        title="ADA Standards of Care 2025 — Psychosocial Care, Diabetes Distress & Sick Days",
        organization="American Diabetes Association (ADA)",
        url="https://diabetesjournals.org/care/article/48/Supplement_1/S86",
        published_date="2025-01",
        category="wellbeing",
        tags=("wellbeing", "stress", "burnout", "dds2", "sleep", "fatigue", "mental", "sick_day", "neuropathy"),
        body=(
            "Diabetes distress (feeling overwhelmed by daily glucose demands or feeling like one is failing their routine) "
            "is common and distinct from clinical depression. The 2-item Diabetes Distress Scale (DDS-2) flags elevated "
            "distress when the mean score is 3.0 or higher (scale 1-6), warranting empathetic clinician discussion and "
            "practical workload simplification rather than blame.\n\n"
            "Short sleep (<6 hours) and high psychological stress frequently co-occur with elevated morning glucose due to "
            "counter-regulatory stress hormones (cortisol, adrenaline). Observational logs should highlight co-occurrence "
            "without making unproven single-factor causal claims.\n\n"
            "Physical symptom screening & sick-day care: Persistent foot tingling/numbness (neuropathy screen), blurry "
            "vision (retinopathy/hyperglycemia screen), non-healing wounds, or recurrent unexplained dizziness should be "
            "flagged for the patient's Doctor Visit Report. During illness (fever, infection, vomiting), patients should "
            "hydrate regularly, check glucose every 3-4 hours, never stop basal insulin without medical guidance, and seek "
            "urgent care if unable to keep fluids down."
        ),
    ),
)
