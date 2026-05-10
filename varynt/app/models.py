from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator


class LeadSource(str, Enum):
    WEBSITE_FORM = "website_form"
    CHAT_WIDGET = "chat_widget"
    WHATSAPP = "whatsapp"
    API = "api"


class LeadTier(str, Enum):
    HOT = "hot"
    WARM = "warm"
    COLD = "cold"


class LeadInput(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    phone: Optional[str] = Field(None, max_length=20)
    company: Optional[str] = Field(None, max_length=100)
    message: str = Field(..., min_length=5, max_length=2000)
    budget: Optional[str] = None
    timeline: Optional[str] = None
    source: LeadSource = LeadSource.WEBSITE_FORM

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        if v and not v.replace("+", "").replace("-", "").replace(" ", "").isdigit():
            raise ValueError("Invalid phone number format")
        return v


class ScoringBreakdown(BaseModel):
    budget_score: float = 0.0
    timeline_score: float = 0.0
    message_intent_score: float = 0.0
    completeness_score: float = 0.0
    total: float = 0.0


class ClassificationResult(BaseModel):
    tier: LeadTier
    score: float
    breakdown: ScoringBreakdown
    reasoning: str


class LeadResponse(BaseModel):
    lead_id: str
    classification: ClassificationResult
    personalized_response: str
    next_action: str
    processed_at: datetime


class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None
    code: str


# ── Vector search ──────────────────────────────────────────────────────────────

class SearchRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=1000)
    n_results: int = Field(5, ge=1, le=20)
    tier_filter: Optional[LeadTier] = None


class SearchHit(BaseModel):
    lead_id: str
    text: str
    similarity: float
    metadata: dict


class SearchResponse(BaseModel):
    query: str
    total_indexed: int
    results: list[SearchHit]
