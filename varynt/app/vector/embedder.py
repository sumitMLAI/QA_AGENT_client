import logging
from functools import lru_cache
from typing import Union

from sentence_transformers import SentenceTransformer

log = logging.getLogger(__name__)

MODEL_NAME = "all-MiniLM-L6-v2"  # 384-dim, fast, good quality for semantic similarity


@lru_cache(maxsize=1)
def _model() -> SentenceTransformer:
    log.info("Loading embedding model: %s", MODEL_NAME)
    return SentenceTransformer(MODEL_NAME)


def embed(text: str) -> list[float]:
    return _model().encode(text, normalize_embeddings=True).tolist()


def embed_batch(texts: list[str]) -> list[list[float]]:
    return _model().encode(texts, normalize_embeddings=True, batch_size=32).tolist()


def build_lead_text(name: str, company: str | None, message: str, budget: str | None, timeline: str | None) -> str:
    """Canonical text representation of a lead for embedding."""
    parts = [message]
    if company:
        parts.append(f"Company: {company}")
    if budget:
        parts.append(f"Budget: {budget}")
    if timeline:
        parts.append(f"Timeline: {timeline}")
    return " | ".join(parts)
