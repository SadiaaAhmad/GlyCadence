# GlyCadence MCP Server (`glycadence-clinical-mcp`)

A Model Context Protocol (MCP) server exposing GlyCadence's deterministic clinical safety, nutrition, Ramadan IDF-DAR, exercise, and RAG verification tools over stdio JSON-RPC 2.0 (or `FastMCP` when `mcp` is installed).

## Exposed MCP Tools
1. `check_glucose_safety` — ADA 2025 target bounds (70–180 mg/dL) + urgent 15-15 hypoglycemia & >250 mg/dL rules.
2. `evaluate_meal_glycemic_load` — Net carbs, estimated glycaemic load (GL), and glucose-aware meal verdict.
3. `check_ramadan_idf_dar_risk` — IDF-DAR 2021 fasting risk score, tier, and mandatory break-fast rules.
4. `check_pre_workout_safety` — Mover pre-exercise safety zone check (100–249 mg/dL).
5. `verify_clinical_reply` — Deterministic safety verifier blocking ungrounded numbers, causal overclaims, and unsafe dosing language.
6. `query_clinical_knowledge` — Search curated ADA 2025, IDF-DAR, and USDA reference documents with citations.

## Run Locally
```bash
python mcp_server/glycadence_mcp.py
```
