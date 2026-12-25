---
name: clinical-rag-verifier
description: Execute strict tenant-isolated Hybrid RAG (Dense Cosine + BM25 RRF) and deterministic safety verification before any AI output reaches the patient.
---

# Hybrid RAG & Deterministic Verifier Skill

## Pipeline
1. **Curated Clinical Corpus + Private Patient Store:** Indexes ADA 2025, IDF-DAR 2021, USDA nutrition guidelines, and per-patient records in PostgreSQL `rag_chunks`.
2. **Strict Isolation:** Filters SQL queries strictly to `scope='global' OR (scope='patient' AND patient_id=current_patient)`.
3. **Hybrid Retrieval:** Combines Dense Cosine similarity + BM25 keyword scores via Reciprocal Rank Fusion (RRF) with patient-context reranking.
4. **Deterministic Verifier Gate:** Validates numeric grounding, blocks causal/prescriptive overclaims, checks allergies & renal contradictions, and attaches traceable source citations.
