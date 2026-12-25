# GlyCadence

**Verified Multi-Agent Diabetes & Wellbeing Intelligence Companion**

- **Live Showcase Webpage (GitHub Pages):** https://sadiaaahmad.github.io/GlyCadence/
- **Live Cloud Backend (Railway):** https://glycadence-production.up.railway.app/api/v1/health
- **Course:** CS325 Software Engineering — Final Project
- **Team:** Sadia Ahmad (`2024553`) · Eshaal Shahab (`2024160`)

---

## What GlyCadence Does

GlyCadence is a full-stack Android mobile (**Flutter**), Web (**Next.js 16**), and Cloud (**FastAPI + PostgreSQL on Railway**) diabetes & mental wellbeing companion built around **CADIE** (Central Orchestrator) and **7 Specialist AI Subagents**:

1. **Rhythm** — 24h & 7-day glucose analytics, TIR/TBR/TAR (70–180 mg/dL), nocturnal low safety, and urgent 15-15 / ≥250 mg/dL deterministic safety gates.
2. **Plate & Kitchen Chef** — Glucose-reactive Pakistani meal plans (Breakfast / Lunch / Snack / Dinner) unified across `My Plan`, `Ask Cadie`, and `Today`, plus an exact-quantity USDA macro calculator.
3. **Dose Diary** — Medication tracking (`taken` / `delayed` / `skipped`), refill reminders, and ADA 2025 clinical discussion points (including eGFR renal safety).
4. **Kindred** — Empathetic mental wellbeing companion with persistent conversation history, trigger learning, and clinician-ready clinical summaries for doctor visits.
5. **Mover** — Pre-workout glucose safety check (100–249 mg/dL) and guided 15-minute post-meal walking & strength routines.
6. **Roza Guide** — Deterministic **IDF-DAR 2021** Ramadan fasting risk check + adaptive Suhoor & Iftar recommendations.
7. **Visit Notes** — 1-tap printable **Doctor Visit Report PDF** combining glucose trends, Kindred clinical insights, and doctor discussion points.

---

## Core Agentic & Software Engineering Architecture

| Layer | Implementation |
| --- | --- |
| **Orchestration & Subagents** | LangGraph + CADIE Orchestrator (`backend/app/agents/cadie.py`) coordinating 7 specialist agents (`backend/app/agents/specialists.py`) + Google ADK wrapper (`adk_agent/glycadence_adk/agent.py`) |
| **Structured Tool Calling** | Deterministic clinical calculators (`detect_urgent_safety_trigger`, `compute_personalized_meal_plan`, `compute_idf_dar_risk`, `check_pre_workout_safety`, `extract_and_learn_from_text`, `retrieve_hybrid`) |
| **MCP Server** | `mcp_server/glycadence_mcp.py` — Standard Model Context Protocol (FastMCP & JSON-RPC 2.0 stdio) exposing 6 clinical tools |
| **Modular Agent Skills** | 6 self-contained `SKILL.md` playbooks in `skills/` (`glycemic-rhythm`, `pakistani-meal-planner`, `medication-safety-ada`, `kindred-wellbeing`, `ramadan-idf-dar`, `clinical-rag-verifier`) |
| **Hybrid RAG & Verification** | Tenant-isolated Dense + BM25 + Reciprocal Rank Fusion (`backend/app/rag/`) grounded in ADA 2025, IDF-DAR 2021, WHO & USDA + Deterministic Safety Verifier (`backend/app/agents/verifier.py`, `backend/app/rag/reliability.py`) |
| **Dual Voice & Language** | Two-way neural speech-to-text & text-to-speech in **English** and **Roman Urdu** (`mobile/lib/services/voice_service.dart`, `frontend/src/hooks/useVoiceAssistant.ts`) |
| **Shared Patient Learning** | Cross-agent continuous memory (`backend/app/services/patient_learning.py`) persisting preferences, allergies, routines, and triggers in PostgreSQL |

---

## Project Structure

```text
GlyCadence/
├── mobile/             # Flutter standalone Android app (Pixel 8a release APK, notifications, voice)
├── frontend/           # Next.js 16 (App Router), TypeScript, Tailwind CSS, Recharts
├── backend/            # Python 3.11+, FastAPI, LangGraph, Gemini 3.5 Flash-Lite, Hybrid RAG, SQLAlchemy
├── mcp_server/         # Model Context Protocol (MCP) clinical tool server (stdio JSON-RPC 2.0)
├── skills/             # 6 modular domain SKILL.md agent playbooks
├── adk_agent/          # Google Agent Development Kit (ADK) clinical tool wrapper
├── database/           # Alembic migrations & seed scripts
├── docs/               # GitHub Pages showcase website & walkthrough video
└── .github/workflows/  # Automated CI pipeline (PostgreSQL + Alembic + Pytest + MCP check)
```

---

## Running Locally

### 1. Backend (FastAPI + PostgreSQL)
```bash
cd backend
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8010
```
- API Docs: `http://localhost:8010/docs`
- Health Check: `GET http://localhost:8010/api/v1/health`
- AI Health Check: `GET http://localhost:8010/api/v1/health/ai`

### 2. Web Frontend (Next.js)
```bash
cd frontend
npm install
npm run dev
```
- Web App: `http://localhost:3000`

### 3. Mobile App (Flutter Android)
```bash
cd mobile
flutter pub get
flutter run
# Or build a standalone release APK connected to Railway Cloud:
flutter build apk --release
```

### 4. MCP Clinical Server
```bash
python mcp_server/glycadence_mcp.py
```

### 5. Verification Tests
```bash
cd backend
pytest tests/test_health.py tests/test_rag_personalization_and_voice.py -v
```
