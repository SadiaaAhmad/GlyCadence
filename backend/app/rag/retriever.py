"""Hybrid Dense + BM25 Reciprocal Rank Fusion (RRF) retriever with patient-context reranking."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Patient
from app.models.rag import RagChunk
from app.rag.chunker import tokenize
from app.rag.embeddings import cosine_similarity, embed_text
from app.rag.vector_store import ensure_global_knowledge_indexed, sync_patient_rag_index


@dataclass
class RetrievedChunk:
    citation_id: str
    chunk_key: str
    scope: str
    category: str
    source_id: str
    source_title: str
    organization: str
    source_url: str
    source_date: str
    snippet: str
    dense_score: float
    bm25_score: float
    final_score: float

    def to_citation_dict(self) -> dict[str, Any]:
        return asdict(self)


def _bm25_scores(query_tokens: list[str], chunks: list[RagChunk], k1: float = 1.5, b: float = 0.75) -> list[float]:
    n_docs = len(chunks)
    if n_docs == 0 or not query_tokens:
        return [0.0] * n_docs

    doc_lens = [sum((c.token_freqs or {}).values()) for c in chunks]
    avgdl = max(1.0, sum(doc_lens) / n_docs)

    df: dict[str, int] = {}
    for qt in set(query_tokens):
        df[qt] = sum(1 for c in chunks if qt in (c.token_freqs or {}))

    scores: list[float] = []
    for idx, c in enumerate(chunks):
        tf_map = c.token_freqs or {}
        dl = max(1, doc_lens[idx])
        s = 0.0
        for qt in query_tokens:
            freq = tf_map.get(qt, 0)
            if freq <= 0:
                continue
            idf = math.log(1.0 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
            denom = freq + k1 * (1.0 - b + b * (dl / avgdl))
            s += idf * (freq * (k1 + 1.0)) / max(1e-6, denom)
        scores.append(s)
    return scores


def retrieve_hybrid(
    db: Session,
    *,
    patient: Patient,
    query: str,
    categories: list[str] | None = None,
    top_k: int = 5,
    include_patient_records: bool = True,
    refresh_patient: bool = True,
) -> list[RetrievedChunk]:
    """Strict tenant-isolated hybrid retrieval (Dense Cosine + BM25 RRF + patient-context reranking)."""
    ensure_global_knowledge_indexed(db)
    if include_patient_records and refresh_patient:
        sync_patient_rag_index(db, patient)

    # STRICT ISOLATION: only global authoritative chunks OR this exact patient's chunks
    if include_patient_records:
        stmt = select(RagChunk).where(
            or_(
                RagChunk.scope == "global",
                (RagChunk.scope == "patient") & (RagChunk.patient_id == patient.id),
            )
        )
    else:
        stmt = select(RagChunk).where(RagChunk.scope == "global")

    if categories:
        stmt = stmt.where(RagChunk.category.in_(categories + ["profile"]))

    candidates = list(db.scalars(stmt).all())
    if not candidates:
        return []

    q_vec, _ = embed_text(query, allow_remote=False)
    q_tokens = tokenize(query)

    dense_vals = [cosine_similarity(q_vec, c.embedding or []) for c in candidates]
    bm25_vals = _bm25_scores(q_tokens, candidates)

    # Ranks for Reciprocal Rank Fusion
    dense_order = sorted(range(len(candidates)), key=lambda i: dense_vals[i], reverse=True)
    bm25_order = sorted(range(len(candidates)), key=lambda i: bm25_vals[i], reverse=True)
    dense_rank = {idx: rank + 1 for rank, idx in enumerate(dense_order)}
    bm25_rank = {idx: rank + 1 for rank, idx in enumerate(bm25_order)}

    # Patient-context reranker signals
    dtype_tok = (patient.diabetes_type or "T2D").lower()
    restrictions = [r.lower() for r in (patient.dietary_restrictions or [])]

    scored: list[tuple[float, int]] = []
    for i, c in enumerate(candidates):
        rrf = (1.0 / (60.0 + dense_rank[i])) + (1.0 / (60.0 + bm25_rank[i]))
        rerank_boost = 0.0
        txt_lower = c.content.lower()

        if categories and c.category in categories:
            rerank_boost += 0.008
        if c.scope == "patient":
            rerank_boost += 0.005
        if dtype_tok in txt_lower:
            rerank_boost += 0.004
        if any(r in txt_lower for r in restrictions):
            rerank_boost += 0.005
        # Penalize zero lexical + near-zero semantic overlap
        if dense_vals[i] < 0.05 and bm25_vals[i] == 0.0:
            rrf *= 0.25

        scored.append((rrf + rerank_boost, i))

    scored.sort(key=lambda t: t[0], reverse=True)

    results: list[RetrievedChunk] = []
    for rank_idx, (final_s, i) in enumerate(scored[:top_k], start=1):
        c = candidates[i]
        results.append(
            RetrievedChunk(
                citation_id=f"C{rank_idx}",
                chunk_key=c.chunk_key,
                scope=c.scope,
                category=c.category,
                source_id=c.source_id,
                source_title=c.source_title,
                organization=c.organization,
                source_url=c.source_url,
                source_date=c.source_date,
                snippet=c.content[:260] + ("…" if len(c.content) > 260 else ""),
                dense_score=round(dense_vals[i], 3),
                bm25_score=round(bm25_vals[i], 3),
                final_score=round(final_s, 4),
            )
        )
    return results
