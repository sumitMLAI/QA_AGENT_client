import logging
from pathlib import Path
from typing import Optional

import chromadb
from chromadb.config import Settings as ChromaSettings

log = logging.getLogger(__name__)

_PERSIST_DIR = Path(__file__).resolve().parent.parent.parent / "vector_store"
_COLLECTION = "leads"

_client: Optional[chromadb.ClientAPI] = None
_collection: Optional[chromadb.Collection] = None


def init_vector_store() -> None:
    global _client, _collection
    _PERSIST_DIR.mkdir(exist_ok=True)
    _client = chromadb.PersistentClient(
        path=str(_PERSIST_DIR),
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    _collection = _client.get_or_create_collection(
        name=_COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )
    log.info("Vector store ready — %d documents indexed.", _collection.count())


def _col() -> chromadb.Collection:
    if _collection is None:
        raise RuntimeError("Vector store not initialised. Call init_vector_store() first.")
    return _collection


def upsert(
    doc_id: str,
    embedding: list[float],
    text: str,
    metadata: dict,
) -> None:
    _col().upsert(
        ids=[doc_id],
        embeddings=[embedding],
        documents=[text],
        metadatas=[metadata],
    )


def query(
    embedding: list[float],
    n_results: int = 5,
    where: Optional[dict] = None,
) -> dict:
    kwargs = dict(
        query_embeddings=[embedding],
        n_results=min(n_results, max(_col().count(), 1)),
        include=["documents", "metadatas", "distances"],
    )
    if where:
        kwargs["where"] = where
    return _col().query(**kwargs)


def count() -> int:
    return _col().count()
