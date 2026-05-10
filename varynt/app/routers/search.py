from fastapi import APIRouter, Depends, HTTPException, status

from app.dependencies import verify_api_key
from app.models import SearchRequest, SearchResponse, SearchHit
from app.services.retrieval import search_similar
from app.vector.store import count

router = APIRouter(prefix="/api/v1/search", tags=["search"], dependencies=[Depends(verify_api_key)])


@router.post("/leads", response_model=SearchResponse)
async def search_leads(req: SearchRequest) -> SearchResponse:
    """
    Semantic similarity search over indexed leads.
    Returns the top N most relevant leads for a given query.
    """
    if count() == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No leads indexed yet. Submit some leads first.",
        )

    hits = search_similar(
        query_text=req.query,
        n_results=req.n_results,
        tier_filter=req.tier_filter.value if req.tier_filter else None,
    )

    return SearchResponse(
        query=req.query,
        total_indexed=count(),
        results=[SearchHit(**h) for h in hits],
    )


@router.get("/stats")
async def vector_stats():
    return {"total_indexed": count()}
