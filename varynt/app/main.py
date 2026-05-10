import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.database import get_db, init_db
from app.dependencies import verify_api_key
from app.models import ErrorResponse, LeadInput, LeadResponse
from app.redis_client import close_redis, health as redis_health, init_redis
from app.routers import search
from app.services.orchestrator import process_lead
from app.vector.store import count as vector_count, init_vector_store

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s  %(message)s",
)
log = logging.getLogger(__name__)
_settings = get_settings()

limiter = Limiter(key_func=get_remote_address, storage_uri=_settings.redis_url)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await init_redis()
    init_vector_store()
    yield
    await close_redis()


app = FastAPI(
    title="VARYNT Lead Qualification API",
    version="1.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])

app.include_router(search.router)


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    log.error("Unhandled: %s", exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(error="Internal server error", code="INTERNAL_ERROR").model_dump(),
    )


@app.get("/health", tags=["ops"])
async def health():
    return {"status": "ok", "redis": await redis_health(), "vectors_indexed": vector_count()}


@app.post("/api/v1/leads/qualify", response_model=LeadResponse, tags=["leads"], dependencies=[Depends(verify_api_key)])
@limiter.limit(f"{_settings.rate_limit_per_minute}/minute")
async def qualify_lead(request: Request, lead: LeadInput, db: AsyncSession = Depends(get_db)):
    return await _handle(lead, db, "authenticated")


@app.post("/api/v1/leads/qualify/public", response_model=LeadResponse, tags=["leads"])
@limiter.limit("60/minute")
async def qualify_lead_public(request: Request, lead: LeadInput, db: AsyncSession = Depends(get_db)):
    return await _handle(lead, db, "public")


async def _handle(lead: LeadInput, db: AsyncSession, source: str) -> LeadResponse:
    try:
        return await process_lead(lead, db)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except Exception as exc:
        log.error("[%s] processing error: %s", source, exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Processing failed. Please try again.")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
