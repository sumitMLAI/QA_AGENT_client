import re
from typing import Optional

from app.config import get_settings
from app.models import ClassificationResult, LeadInput, LeadTier, ScoringBreakdown

_settings = get_settings()

_BUDGET_TIERS = [
    (100_000, 30),
    (50_000, 25),
    (20_000, 20),
    (10_000, 15),
    (5_000, 10),
    (1_000, 5),
]

_TIMELINE_SCORES = [
    ({"asap", "immediately", "urgent", "now", "this week", "today"}, 25.0),
    ({"1 month", "2 months", "3 months", "soon", "next month"}, 18.0),
    ({"6 months", "next year", "someday", "eventually", "exploring"}, 8.0),
]

_INTENT_SCORES = [
    (
        ["ready to start", "let's begin", "sign up", "purchase", "buy", "hire",
         "contract", "proposal", "quote", "pricing", "cost", "how much",
         "get started", "move forward", "next steps"],
        30.0,
    ),
    (
        ["interested", "considering", "looking for", "need help",
         "want to", "would like", "exploring", "evaluating"],
        18.0,
    ),
    (
        ["just curious", "wondering", "maybe", "not sure", "someday",
         "information only", "research"],
        5.0,
    ),
]


def _budget_score(budget: Optional[str]) -> float:
    if not budget:
        return 0.0
    cleaned = budget.lower().replace(",", "").replace("$", "")
    match = re.search(r"(\d+(?:\.\d+)?)\s*([km]?)", cleaned)
    if not match:
        return 5.0
    amount = float(match.group(1)) * {"k": 1_000, "m": 1_000_000}.get(match.group(2), 1)
    return next((float(score) for threshold, score in _BUDGET_TIERS if amount >= threshold), 2.0)


def _timeline_score(timeline: Optional[str]) -> float:
    if not timeline:
        return 5.0
    t = timeline.lower()
    return next((score for keywords, score in _TIMELINE_SCORES if any(k in t for k in keywords)), 12.0)


def _intent_score(message: str) -> float:
    msg = message.lower()
    for keywords, score in _INTENT_SCORES:
        if any(k in msg for k in keywords):
            return score
    return min(15.0, len(msg.split()) * 0.3)


def _completeness_score(lead: LeadInput) -> float:
    return sum([
        5.0 if lead.phone else 0.0,
        5.0 if lead.company else 0.0,
        3.0 if lead.budget else 0.0,
        2.0 if lead.timeline else 0.0,
    ])


def score_lead(lead: LeadInput) -> ClassificationResult:
    b = _budget_score(lead.budget)
    t = _timeline_score(lead.timeline)
    i = _intent_score(lead.message)
    c = _completeness_score(lead)
    total = min(b + t + i + c, 100.0)

    if total >= _settings.hot_threshold:
        tier = LeadTier.HOT
        reasoning = f"Score {total:.1f} — strong budget, urgent timeline, clear purchase intent."
    elif total >= _settings.warm_threshold:
        tier = LeadTier.WARM
        reasoning = f"Score {total:.1f} — buying signals present, needs nurturing."
    else:
        tier = LeadTier.COLD
        reasoning = f"Score {total:.1f} — early-stage or exploratory inquiry."

    return ClassificationResult(
        tier=tier,
        score=round(total, 2),
        breakdown=ScoringBreakdown(
            budget_score=b,
            timeline_score=t,
            message_intent_score=i,
            completeness_score=c,
            total=total,
        ),
        reasoning=reasoning,
    )
