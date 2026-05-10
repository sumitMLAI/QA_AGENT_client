import logging
from typing import Optional

from groq import APIError, APITimeoutError, AsyncGroq, RateLimitError

from app.config import get_settings
from app.models import ClassificationResult, LeadInput, LeadTier

log = logging.getLogger(__name__)
_settings = get_settings()

_TIER_INSTRUCTIONS = {
    LeadTier.HOT: (
        "HOT lead — high intent, likely ready to buy. Be direct. Acknowledge their need, "
        "confirm you can help, and propose a concrete next step. Under 120 words."
    ),
    LeadTier.WARM: (
        "WARM lead — interested but not committed. Be helpful. Address their question, "
        "offer value (case study, free audit), invite a low-friction next step. Under 120 words."
    ),
    LeadTier.COLD: (
        "COLD lead — early stage. Be welcoming and educational. Share a useful insight, "
        "keep the door open, don't push for a sale. Under 100 words."
    ),
}

_FALLBACK_TEMPLATES = {
    LeadTier.HOT: (
        "Hi {name},\n\nThanks for reaching out — sounds like you're ready to move forward. "
        "Let's set up a quick call to align on your goals and get a proposal over to you.\n\n"
        "When works best for you this week?\n\nBest,\nThe VARYNT Team"
    ),
    LeadTier.WARM: (
        "Hi {name},\n\nGreat to hear from you. We've helped businesses like yours get real results "
        "and I think we can do the same for you. Would a 20-minute call work?\n\nBest,\nThe VARYNT Team"
    ),
    LeadTier.COLD: (
        "Hi {name},\n\nThanks for getting in touch. Happy to help you explore your options — "
        "I'll send over some resources that might be useful at this stage.\n\nBest,\nThe VARYNT Team"
    ),
}

NEXT_ACTIONS = {
    LeadTier.HOT: "Schedule discovery call within 2 hours — assign to senior sales rep",
    LeadTier.WARM: "Add to nurture sequence — follow up in 48 hours with case study",
    LeadTier.COLD: "Add to drip campaign — review in 30 days",
}


def _build_prompt(lead: LeadInput, classification: ClassificationResult) -> str:
    extras = "".join([
        f"\nBudget: {lead.budget}" if lead.budget else "",
        f"\nTimeline: {lead.timeline}" if lead.timeline else "",
    ])
    return (
        f"You are a sales rep for VARYNT, a digital growth agency.\n"
        f"Write a personalised reply to this lead.\n\n"
        f"Name: {lead.name}\n"
        f"Company: {lead.company or 'N/A'}\n"
        f"Message: \"{lead.message}\"{extras}\n"
        f"Tier: {classification.tier.value.upper()} ({classification.score}/100)\n\n"
        f"Instructions: {_TIER_INSTRUCTIONS[classification.tier]}\n\n"
        f"Start with \"Hi {lead.name},\" — no subject line."
    )


async def generate_response(lead: LeadInput, classification: ClassificationResult) -> str:
    prompt = _build_prompt(lead, classification)
    try:
        client = AsyncGroq(api_key=_settings.groq_api_key)
        result = await client.chat.completions.create(
            model=_settings.groq_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
            max_tokens=300,
            timeout=10.0,
        )
        return result.choices[0].message.content.strip()
    except RateLimitError:
        log.warning("Groq rate limit — falling back to template")
    except APITimeoutError:
        log.warning("Groq timeout — falling back to template")
    except (APIError, Exception) as exc:
        log.error("Groq error: %s", exc)

    return _FALLBACK_TEMPLATES[classification.tier].format(name=lead.name)
