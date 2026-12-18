"""Dense embedding provider: Google Gemini Embeddings with deterministic local semantic fallback."""

from __future__ import annotations

import hashlib
import logging
import math
import numpy as np

from app.agents.llm import _is_gemini_key_usable
from app.core.config import get_settings
from app.rag.chunker import tokenize

logger = logging.getLogger(__name__)

LOCAL_DIM = 128
GEMINI_EMBED_MODEL = "text-embedding-004"

# Domain synonym clusters so local fallback vectors preserve clinical/nutrition semantics
_SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("sugar", "glucose", "bg", "glycemic", "glycaemic", "reading", "tir", "hba1c"),
    ("low", "hypo", "hypoglycemia", "shaky", "sweating", "15", "juice"),
    ("high", "hyper", "hyperglycemia", "spike", "excursion", "ketones", "water"),
    ("meal", "food", "eat", "diet", "recipe", "breakfast", "lunch", "dinner", "snack", "carb", "carbs", "fibre", "fiber"),
    ("desi", "pakistani", "roti", "daal", "chana", "tikka", "rice", "paratha", "oats", "dalia"),
    ("vegetarian", "veg", "meatless", "plant", "paneer", "tofu", "lentils"),
    ("allergy", "allergic", "restriction", "gluten", "dairy", "lactose", "nut", "nuts", "celiac"),
    ("medicine", "medication", "meds", "drug", "dose", "metformin", "insulin", "sulfonylurea", "gliclazide", "sglt2", "glp1", "dpp4"),
    ("kidney", "renal", "egfr", "ckd", "creatinine"),
    ("exercise", "workout", "walk", "walking", "strength", "aerobic", "gym", "activity", "stretch"),
    ("ramadan", "roza", "fast", "fasting", "suhoor", "iftar", "idf", "dar"),
    ("wellbeing", "stress", "burnout", "distress", "dds2", "sleep", "fatigue", "tired", "mood", "mental", "sick"),
)
_SYNONYM_MAP: dict[str, int] = {}
for g_idx, grp in enumerate(_SYNONYM_GROUPS):
    for tok in grp:
        _SYNONYM_MAP[tok] = g_idx


def local_embed_text(text: str, dim: int = LOCAL_DIM) -> list[float]:
    """Deterministic, normalized local semantic + hashed-trigram dense vector."""
    vec = np.zeros(dim, dtype=np.float32)
    tokens = tokenize(text)
    if not tokens:
        return vec.tolist()
    for tok in tokens:
        # Hash token into vector space
        h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if ((h >> 16) & 1) == 0 else -1.0
        vec[idx] += sign * 1.0
        # Add domain-cluster signal in first len(_SYNONYM_GROUPS) dims
        if tok in _SYNONYM_MAP:
            vec[_SYNONYM_MAP[tok]] += 2.2
        # Add character 3-gram signal for fuzzy matching (e.g. metformin/metform)
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                tri = tok[i : i + 3]
                th = int(hashlib.blake2b(tri.encode("utf-8"), digest_size=4).hexdigest(), 16)
                vec[th % dim] += 0.35 if ((th >> 8) & 1) == 0 else -0.35
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec = vec / norm
    return [round(float(x), 5) for x in vec]


def embed_text(text: str, *, allow_remote: bool = False) -> tuple[list[float], str]:
    """Return (normalized_vector, model_name). Uses Gemini embeddings when allow_remote=True and key is configured."""
    if allow_remote:
        settings = get_settings()
        if _is_gemini_key_usable(settings.gemini_api_key):
            try:
                from google import genai

                client = genai.Client(api_key=settings.gemini_api_key)
                resp = client.models.embed_content(model=GEMINI_EMBED_MODEL, contents=text)
                vals = resp.embeddings[0].values if resp.embeddings else None
                if vals:
                    arr = np.array(vals, dtype=np.float32)
                    norm = float(np.linalg.norm(arr))
                    if norm > 0:
                        arr = arr / norm
                    return [round(float(x), 5) for x in arr], GEMINI_EMBED_MODEL
            except Exception as exc:
                logger.warning("Gemini embedding unavailable (%s); using local_semantic_v1.", exc.__class__.__name__)
    return local_embed_text(text), "local_semantic_v1"


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom <= 1e-9:
        return 0.0
    sim = float(np.dot(va, vb) / denom)
    return max(0.0, min(1.0, sim)) if not math.isnan(sim) else 0.0
