import logging
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import save_lead
from app.models import LeadInput, LeadResponse
from app.services.retrieval import index_lead
from app.redis_client import (
    cache_response,
    get_cached_response,
    is_duplicate,
    mark_submitted,
    response_cache_key,
)
from app.services.ai_response import NEXT_ACTIONS, generate_response
from app.services.scoring import score_lead

log = logging.getLogger(__name__)


async def process_lead(lead: LeadInput, db: AsyncSession) -> LeadResponse:
    lead_id = str(uuid.uuid4())
    log.info("[%s] %s via %s", lead_id, lead.email, lead.source.value)

    if await is_duplicate(lead.email):
        log.info("[%s] duplicate blocked", lead_id)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="We already received your enquiry. Please wait a few minutes before resubmitting.",
        )

    classification = score_lead(lead)
    log.info("[%s] %s (%.1f)", lead_id, classification.tier.value, classification.score)

    cache_key = response_cache_key(lead.email, lead.message, classification.tier.value)
    response = await get_cached_response(cache_key)

    if response:
        log.info("[%s] cache hit", lead_id)
    else:
        response = await generate_response(lead, classification)
        await cache_response(cache_key, response)

    await mark_submitted(lead.email)

    try:
        await save_lead(db, lead_id, lead, {
            "classification": classification,
            "personalized_response": response,
            "next_action": NEXT_ACTIONS[classification.tier],
        })
    except Exception as exc:
        log.error("[%s] db save failed (non-fatal): %s", lead_id, exc)

    try:
        index_lead(
            lead_id=lead_id,
            name=lead.name,
            email=lead.email,
            company=lead.company,
            message=lead.message,
            budget=lead.budget,
            timeline=lead.timeline,
            tier=classification.tier.value,
            score=classification.score,
            source=lead.source.value,
        )
    except Exception as exc:
        log.error("[%s] vector index failed (non-fatal): %s", lead_id, exc)

    return LeadResponse(
        lead_id=lead_id,
        classification=classification,
        personalized_response=response,
        next_action=NEXT_ACTIONS[classification.tier],
        processed_at=datetime.now(timezone.utc),
    )
