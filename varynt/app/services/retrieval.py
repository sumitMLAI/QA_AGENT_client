from typing import Optional

from app.vector.embedder import build_lead_text, embed
from app.vector.store import count, query, upsert


def index_lead(
    lead_id: str,
    name: str,
    email: str,
    company: Optional[str],
    message: str,
    budget: Optional[str],
    timeline: Optional[str],
    tier: str,
    score: float,
    source: str,
) -> None:
    text = build_lead_text(name, company, message, budget, timeline)
    embedding = embed(text)
    upsert(
        doc_id=lead_id,
        embedding=embedding,
        text=text,
        metadata={
            "lead_id": lead_id,
            "name": name,
            "email": email,
            "company": company or "",
            "tier": tier,
            "score": score,
            "source": source,
        },
    )


def search_similar(
    query_text: str,
    n_results: int = 5,
    tier_filter: Optional[str] = None,
) -> list[dict]:
    if count() == 0:
        return []

    embedding = embed(query_text)
    where = {"tier": tier_filter} if tier_filter else None
    results = query(embedding, n_results=n_results, where=where)

    hits = []
    ids       = results.get("ids", [[]])[0]
    docs      = results.get("documents", [[]])[0]
    metas     = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    for doc_id, doc, meta, dist in zip(ids, docs, metas, distances):
        hits.append({
            "lead_id":    doc_id,
            "text":       doc,
            "similarity": round(1 - dist, 4),   # cosine distance → similarity
            "metadata":   meta,
        })

    return sorted(hits, key=lambda x: x["similarity"], reverse=True)
