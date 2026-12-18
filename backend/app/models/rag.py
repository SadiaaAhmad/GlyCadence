from datetime import datetime, timezone
import uuid

from sqlalchemy import DateTime, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class RagChunk(Base):
    """Traceable knowledge & patient-scoped RAG chunk stored in PostgreSQL."""

    __tablename__ = "rag_chunks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    chunk_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # "global" | "patient"
    patient_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    source_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_title: Mapped[str] = mapped_column(String(255), nullable=False)
    organization: Mapped[str] = mapped_column(String(128), nullable=False)
    source_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    source_date: Mapped[str] = mapped_column(String(32), nullable=False, default="2025")

    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_freqs: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    embedding: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    embedding_model: Mapped[str] = mapped_column(String(64), nullable=False, default="local_semantic_v1")
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        Index("idx_rag_chunks_scope_patient_cat", "scope", "patient_id", "category"),
    )
