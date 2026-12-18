"""Section-aware overlapping chunker and lexical tokenizer for hybrid BM25 + dense RAG."""

from __future__ import annotations

from collections import Counter
import re

STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
        "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "was", "were",
        "with", "your", "you", "my", "me", "i", "we", "our", "their", "they", "can", "will",
    }
)
TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if len(t) >= 2 and t not in STOPWORDS]


def compute_token_freqs(text: str) -> dict[str, int]:
    return dict(Counter(tokenize(text)))


def chunk_text(text: str, *, max_words: int = 95, overlap_words: int = 20) -> list[str]:
    """Split text along paragraph boundaries first, then apply overlapping word windows."""
    paragraphs = [p.strip() for p in text.strip().split("\n\n") if p.strip()]
    chunks: list[str] = []
    for para in paragraphs:
        words = para.split()
        if len(words) <= max_words:
            chunks.append(para)
            continue
        start = 0
        while start < len(words):
            end = min(len(words), start + max_words)
            piece = " ".join(words[start:end]).strip()
            if piece:
                chunks.append(piece)
            if end >= len(words):
                break
            start = max(0, end - overlap_words)
    return chunks
