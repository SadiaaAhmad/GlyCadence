"""End-to-end verification tests for RAG pipeline, patient isolation, personalization, bias verification & voice walkthrough."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.database import get_engine
from app.main import app
from app.models import ClinicalRecord, Patient, PatientMemory
from app.rag.reliability import verify_rag_recommendation
from app.rag.retriever import RetrievedChunk


def _auth_headers(client: TestClient, email: str) -> tuple[dict[str, str], str]:
    client.post("/api/v1/auth/register", json={"email": email, "password": "TestPassword123!"})
    tok = client.post("/api/v1/auth/login", json={"email": email, "password": "TestPassword123!"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    pts = client.get("/api/v1/patients", headers=headers).json()
    return headers, pts[0]["id"]


def test_rag_isolation_personalization_and_voice_walkthrough() -> None:
    with TestClient(app) as client:
        # Patient A: Vegetarian + Gluten-Free T2D
        h_a, pid_a = _auth_headers(client, f"rag_pat_a_{uuid.uuid4().hex[:6]}@example.com")
        client.patch(
            f"/api/v1/patients/{pid_a}",
            json={"display_name": "Patient VegGF", "dietary_restrictions": ["vegetarian", "gluten_free"]},
            headers=h_a,
        )
        client.put(f"/api/v1/patients/{pid_a}/preferences", json={"vegetarian": True}, headers=h_a)
        client.post(
            f"/api/v1/patients/{pid_a}/daily-pulse",
            json={"slot": "morning", "glucose_mg_dl": 195, "meds_taken_status": "taken", "feeling_note": "secret_patient_a_note_xyz"},
            headers=h_a,
        )

        # Patient B: T1D non-vegetarian
        h_b, pid_b = _auth_headers(client, f"rag_pat_b_{uuid.uuid4().hex[:6]}@example.com")
        engine = get_engine()
        assert engine is not None
        with Session(bind=engine) as db:
            pb = db.get(Patient, uuid.UUID(pid_b))
            assert pb is not None
            pb.diabetes_type = "T1D"
            db.add(
                PatientMemory(
                    id=uuid.uuid4(),
                    patient_id=pb.id,
                    cohort_type=pb.cohort_type,
                    fact_type="other",
                    fact_text="secret_patient_b_note_999",
                    confidence="high",
                )
            )
            # Also give Patient A an eGFR = 24 lab to verify renal-safe medicine grounding
            pa = db.get(Patient, uuid.UUID(pid_a))
            assert pa is not None
            db.add(
                ClinicalRecord(
                    id=uuid.uuid4(),
                    patient_id=pa.id,
                    cohort_type=pa.cohort_type,
                    recorded_at=datetime.now(timezone.utc),
                    egfr=24.0,
                    source_dataset="app_user",
                )
            )
            db.commit()

        # 1. Strict RAG Tenant Isolation
        rag_a = client.post(
            f"/api/v1/patients/{pid_a}/rag/query",
            json={"query": "what is my personal note and kidney medication guidance", "mode": "deterministic_fallback"},
            headers=h_a,
        )
        assert rag_a.status_code == 200
        rj_a = rag_a.json()
        assert "secret_patient_b_note_999" not in str(rj_a)
        assert len(rj_a["verification"]["citations"]) >= 2
        assert rj_a["voice_walkthrough"]

        rag_b = client.post(
            f"/api/v1/patients/{pid_b}/rag/query",
            json={"query": "what is my personal note and T1D insulin guidance", "mode": "deterministic_fallback"},
            headers=h_b,
        )
        assert rag_b.status_code == 200
        assert "secret_patient_a_note_xyz" not in str(rag_b.json())

        # 2. Personalized Meals & Ramadan Respect Restrictions (no meat/chicken/wheat for Patient A)
        mp_a = client.get(f"/api/v1/patients/{pid_a}/meals/plan", headers=h_a)
        assert mp_a.status_code == 200
        mpj = mp_a.json()
        assert mpj["verification"]["reliability_score_pct"] >= 80
        for sl in mpj["slots"]:
            for rec in sl["recommended_recipes"]:
                nm = rec["name"].lower()
                assert "chicken" not in nm and "tikka" not in nm and "roti" not in nm

        roza_a = client.get(f"/api/v1/patients/{pid_a}/fasting/plan", headers=h_a)
        assert roza_a.status_code == 200
        roza_card = roza_a.json()["roza"]["cards"][0]
        assert "tikka" not in roza_card["iftar_name"].lower()

        # 3. Personalized Medicine Recommendations (eGFR < 30 for A, T1D insulin for B)
        med_a = client.get(f"/api/v1/patients/{pid_a}/medicines/summary", headers=h_a).json()
        assert any("egfr" in r["title"].lower() or "renal" in r["title"].lower() for r in med_a["agent_recommendations"])
        assert len(med_a["verification"]["citations"]) >= 1

        med_b = client.get(f"/api/v1/patients/{pid_b}/medicines/summary", headers=h_b).json()
        assert any("type 1" in r["title"].lower() or "insulin" in r["option_class"].lower() for r in med_b["agent_recommendations"])

        # 4. Personalized Exercise Routines + Verification
        ex_a = client.get(f"/api/v1/patients/{pid_a}/exercise/plan", headers=h_a).json()
        assert len(ex_a["mover"]["cards"][0]["recommended_routines"]) == 3
        assert len(ex_a["verification"]["citations"]) >= 1

        # 5. Voice Walkthrough API
        vw = client.post(
            f"/api/v1/patients/{pid_a}/voice/walkthrough",
            json={"topic": "my meal and kidney safety plan", "domain": "medications"},
            headers=h_a,
        )
        assert vw.status_code == 200
        assert "percent" in vw.json()["spoken_script"].lower()
        assert vw.json()["verification"]["reliability_score_pct"] >= 70


def test_bias_and_contradiction_verifier_flags_unsafe_outputs() -> None:
    dummy_chunk = RetrievedChunk(
        citation_id="C1",
        chunk_key="global:ada:c0",
        scope="global",
        category="nutrition",
        source_id="ada-2025",
        source_title="ADA 2025",
        organization="ADA",
        source_url="https://diabetesjournals.org/",
        source_date="2025",
        snippet="Vegetarian patients should avoid chicken and meat.",
        dense_score=0.8,
        bm25_score=3.0,
        final_score=0.04,
    )
    bad_veg = verify_rag_recommendation(
        domain="meals",
        text="Eat grilled chicken tikka for dinner.",
        retrieved_chunks=[dummy_chunk],
        vegetarian=True,
    )
    assert "contradiction_vegetarian_restriction" in bad_veg["flags"]
    assert bad_veg["verification_status"] == "needs_doctor_review"

    bad_renal = verify_rag_recommendation(
        domain="medications",
        text="Start taking Metformin 500mg daily.",
        retrieved_chunks=[dummy_chunk],
        egfr=22.0,
    )
    assert "renal_egfr_metformin_caution" in bad_renal["flags"]
    assert "prescriptive_language_detected" in bad_renal["flags"]
    assert bad_renal["verification_status"] == "needs_doctor_review"
