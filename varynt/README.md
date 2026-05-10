# VARYNT — AI Lead Qualification System

FastAPI + Groq (Llama 3) pipeline that classifies inbound leads and generates personalised responses.

## Quick Start

```bash
cd varynt
cp .env.example .env          # add your GROQ_API_KEY
pip install -r requirements.txt
uvicorn app.main:app --reload
```

API docs: http://localhost:8000/docs

## Architecture

```
Lead Input (form/chat/WhatsApp/API)
        │
        ▼
FastAPI  ──► Auth (X-API-Key) + Rate Limiting (slowapi)
        │
        ▼
Validation Layer (Pydantic)
        │
        ▼
Scoring Engine  ──► 4 signals: budget + timeline + message intent + completeness
        │
        ▼
Classifier  ──► HOT (≥70) / WARM (≥40) / COLD (<40)
        │
        ▼
Groq AI Response  ──► tier-aware prompt → personalised reply (fallback template on error)
        │
        ▼
SQLite DB  ──► persist lead + result
        │
        ▼
LeadResponse JSON  ──► lead_id, tier, score, ai_response, next_action
```

## Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/health` | None | Health check |
| POST | `/api/v1/leads/qualify` | X-API-Key header | Authenticated (CRM/backend) |
| POST | `/api/v1/leads/qualify/public` | None (rate-limited) | Frontend forms & chat widgets |

## Scoring Breakdown (0–100)

| Signal | Max Points | Logic |
|--------|-----------|-------|
| Budget | 30 | Parsed from free text — higher budget = higher score |
| Timeline | 25 | "ASAP" = 25, "3 months" = 18, "someday" = 8 |
| Message Intent | 30 | Keyword matching: buy/pricing/proposal > interested > curious |
| Completeness | 15 | Phone (+5), company (+5), budget (+3), timeline (+2) |

## Edge Cases Handled

- Groq timeout / rate limit → falls back to tier-specific template response
- DB write failure → logged but doesn't fail the API response
- Malformed phone / email → Pydantic validation error (422)
- Missing optional fields → graceful defaults in scoring
- Rate limit exceeded → 429 with retry-after header

## Production Checklist

- [ ] Replace SQLite with PostgreSQL (`asyncpg`)
- [ ] Replace in-memory rate limiting with Redis (`slowapi` supports it)
- [ ] Add JWT auth for multi-tenant support
- [ ] Add webhook/CRM push (HubSpot, Salesforce) after DB save
- [ ] Add vector store (ChromaDB) for semantic lead deduplication
- [ ] Deploy behind a reverse proxy (nginx) with TLS
