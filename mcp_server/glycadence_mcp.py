"""GlyCadence Model Context Protocol (MCP) Server.

Exposes GlyCadence's deterministic clinical safety, nutrition, Ramadan IDF-DAR,
pre-workout safety, and ADA 2025 / USDA knowledge tools over standard MCP
(supports both official `mcp.server.fastmcp` and standalone JSON-RPC 2.0 stdio).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

# Allow importing backend modules when run from repo root
REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def check_glucose_safety(glucose_mg_dl: float, target_low: float = 70.0, target_high: float = 180.0) -> dict[str, Any]:
    """Evaluate a glucose reading against ADA 2025 target range (70-180 mg/dL) with urgent safety rules."""
    if glucose_mg_dl < 70.0:
        return {
            "zone": "low_urgent",
            "glucose_mg_dl": glucose_mg_dl,
            "action": "Follow the 15-15 rule: take 15g fast-acting sugar (half glass juice or 3 glucose tablets) and recheck in 15 minutes.",
            "source": "ADA Standards of Care 2025 (Glycemic Goals & Hypoglycemia)",
        }
    if glucose_mg_dl >= 250.0:
        return {
            "zone": "high_urgent",
            "glucose_mg_dl": glucose_mg_dl,
            "action": "Do NOT take fast sugar. Hydrate with plain water, avoid vigorous exercise, check ketones if T1D, and contact your doctor if unwell.",
            "source": "ADA Standards of Care 2025 (Hyperglycemia & Sick-Day Safety)",
        }
    if glucose_mg_dl > target_high:
        return {
            "zone": "above_target",
            "glucose_mg_dl": glucose_mg_dl,
            "action": "Above target (70-180 mg/dL). Choose low-GL high-protein meals, hydrate with water, and consider a gentle 15-min walk.",
            "source": "ADA Standards of Care 2025",
        }
    return {
        "zone": "in_target",
        "glucose_mg_dl": glucose_mg_dl,
        "action": f"Within target range ({target_low:.0f}-{target_high:.0f} mg/dL). Maintain steady meal and activity cadence.",
        "source": "ADA Standards of Care 2025",
    }


def evaluate_meal_glycemic_load(
    carbs_g: float,
    sugar_g: float,
    fibre_g: float,
    gi_estimate: float = 50.0,
    latest_glucose_mg_dl: float | None = None,
) -> dict[str, Any]:
    """Compute net carbs, estimated glycaemic load (GL), and glucose-aware meal suitability."""
    net_carbs = max(0.0, carbs_g - fibre_g)
    estimated_gl = round((gi_estimate * net_carbs) / 100.0, 1)
    gl_band = "Low" if estimated_gl <= 10.0 else ("Medium" if estimated_gl <= 19.0 else "High")
    if gl_band == "Low" and sugar_g <= 8.0:
        verdict = "Gentle glycaemic load suited for steady post-meal blood sugar."
    elif gl_band == "Medium":
        verdict = "Moderate load — keep portion measured and pair with protein or a 15-min post-meal walk."
    else:
        verdict = "Higher carb/sugar load — consider splitting portions or pairing with high-fibre vegetables."
    if latest_glucose_mg_dl is not None and latest_glucose_mg_dl >= 180.0:
        verdict += f" Latest glucose is {round(latest_glucose_mg_dl)} mg/dL, so prioritize low-GL options."
    return {
        "net_carbs_g": round(net_carbs, 1),
        "estimated_gl": estimated_gl,
        "gl_band": gl_band,
        "suitability_verdict": verdict,
        "source": "USDA FoodData Central & International GI/GL Tables",
    }


def check_ramadan_idf_dar_risk(
    diabetes_type: str = "T2D",
    uses_insulin: bool = False,
    uses_sulfonylurea: bool = False,
    recent_hypo_count: int = 0,
    egfr: float | None = None,
    pregnant: bool = False,
) -> dict[str, Any]:
    """Compute deterministic IDF-DAR 2021 Ramadan fasting risk tier and break-the-fast safety rules."""
    score = 0.0
    reasons: list[str] = []
    if diabetes_type.upper() == "T1D":
        score += 1.0
        reasons.append("Type 1 diabetes (+1)")
    if uses_insulin:
        score += 3.0
        reasons.append("Insulin regimen (+3)")
    if uses_sulfonylurea:
        score += 1.5
        reasons.append("Sulfonylurea therapy (+1.5)")
    if recent_hypo_count >= 1:
        score += 3.5
        reasons.append(f"Recent hypoglycaemia events ({recent_hypo_count}) (+3.5)")
    if egfr is not None and egfr < 45:
        score += 4.0
        reasons.append(f"Reduced kidney function eGFR {egfr} (+4)")
    if pregnant:
        score += 6.5
        reasons.append("Pregnancy (+6.5)")
    tier = "high" if score > 6.0 else ("moderate" if score >= 3.5 else "low")
    return {
        "score": round(score, 1),
        "risk_tier": tier,
        "reasons": reasons or ["No elevated IDF-DAR risk factors identified"],
        "break_fast_rules": [
            "Break fast immediately if blood glucose drops below 70 mg/dL.",
            "Break fast immediately if blood glucose rises above 300 mg/dL.",
            "Break fast immediately if feeling dizzy, confused, shaky, or unwell.",
        ],
        "source": "IDF-DAR Practical Guidelines 2021",
    }


def check_pre_workout_safety(glucose_mg_dl: float) -> dict[str, Any]:
    """Verify Mover pre-exercise safety threshold per ADA 2025 physical activity guidelines."""
    if glucose_mg_dl < 100.0:
        return {
            "cleared": False,
            "zone": "low_buffer_needed",
            "guidance": "Take a 15g carbohydrate snack and recheck glucose before starting exercise.",
            "source": "ADA Standards of Care 2025 (Physical Activity)",
        }
    if glucose_mg_dl >= 250.0:
        return {
            "cleared": False,
            "zone": "high_caution",
            "guidance": "Pause vigorous workouts; hydrate and stick to gentle seated stretching until glucose lowers.",
            "source": "ADA Standards of Care 2025 (Physical Activity)",
        }
    return {
        "cleared": True,
        "zone": "safe_to_move",
        "guidance": "Safe pre-exercise range (100-249 mg/dL) for brisk walking or resistance training.",
        "source": "ADA Standards of Care 2025 (Physical Activity)",
    }


def verify_clinical_reply(reply_text: str, allowed_numbers: list[float] | None = None) -> dict[str, Any]:
    """Run GlyCadence's deterministic Safety Verifier gate on an AI draft before patient display."""
    from app.agents.verifier import verify_chat_reply

    rep = verify_chat_reply(
        reply_text=reply_text,
        allowed_numbers=set(allowed_numbers or []),
        urgent_triggered=False,
    )
    return rep.model_dump()


def query_clinical_knowledge(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    """Search GlyCadence's curated authoritative ADA 2025, IDF-DAR, and USDA clinical knowledge base."""
    from app.rag.knowledge_base import AUTHORITATIVE_DOCUMENTS

    q_tokens = {w.lower() for w in query.split() if len(w) >= 3}
    scored: list[tuple[int, Any]] = []
    for doc in AUTHORITATIVE_DOCUMENTS:
        hay = f"{doc.title} {doc.category} {doc.body}".lower()
        hits = sum(1 for tok in q_tokens if tok in hay)
        if hits > 0:
            scored.append((hits, doc))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "source_id": doc.source_id,
            "title": doc.title,
            "organization": doc.organization,
            "date": doc.source_date,
            "category": doc.category,
            "url": doc.url,
            "excerpt": doc.body[:360],
        }
        for _, doc in scored[:top_k]
    ]


TOOL_REGISTRY = {
    "check_glucose_safety": {
        "fn": check_glucose_safety,
        "description": "Classify blood glucose against ADA 70-180 mg/dL target range and urgent 15-15 / >250 rules.",
    },
    "evaluate_meal_glycemic_load": {
        "fn": evaluate_meal_glycemic_load,
        "description": "Compute net carbs, estimated glycaemic load (GL), and glucose-aware meal suitability.",
    },
    "check_ramadan_idf_dar_risk": {
        "fn": check_ramadan_idf_dar_risk,
        "description": "Compute IDF-DAR 2021 Ramadan fasting risk tier and mandatory break-the-fast rules.",
    },
    "check_pre_workout_safety": {
        "fn": check_pre_workout_safety,
        "description": "Check Mover pre-exercise safety thresholds before walking or resistance training.",
    },
    "verify_clinical_reply": {
        "fn": verify_clinical_reply,
        "description": "Run deterministic numeric grounding, causal-overclaim, and dosing safety verification on an AI reply.",
    },
    "query_clinical_knowledge": {
        "fn": query_clinical_knowledge,
        "description": "Retrieve authoritative ADA 2025, IDF-DAR, and USDA clinical excerpts with source citations.",
    },
}


def run_stdio_mcp() -> None:
    """Serve tools via FastMCP if installed, otherwise standard MCP JSON-RPC 2.0 over stdio."""
    try:
        from mcp.server.fastmcp import FastMCP  # type: ignore[import-not-found]

        mcp = FastMCP("glycadence-clinical-mcp")
        for name, meta in TOOL_REGISTRY.items():
            mcp.tool(name=name, description=meta["description"])(meta["fn"])
        mcp.run()
        return
    except ImportError:
        pass

    # Standard MCP JSON-RPC 2.0 stdio fallback (zero external dependencies)
    for raw_line in sys.stdin:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        req = json.loads(raw_line)
        req_id = req.get("id")
        method = req.get("method", "")
        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "glycadence-clinical-mcp", "version": "1.0.0"},
                    "capabilities": {"tools": {}},
                },
            }
        elif method == "tools/list":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "tools": [
                        {"name": k, "description": v["description"], "inputSchema": {"type": "object"}}
                        for k, v in TOOL_REGISTRY.items()
                    ]
                },
            }
        elif method == "tools/call":
            params = req.get("params") or {}
            tname = params.get("name")
            args = params.get("arguments") or {}
            if tname not in TOOL_REGISTRY:
                resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {tname}"}}
            else:
                out = TOOL_REGISTRY[tname]["fn"](**args)
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": json.dumps(out)}]},
                }
        else:
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {}}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    run_stdio_mcp()
