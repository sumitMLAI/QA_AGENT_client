# AI Engineer Assessment — Dream Reflection Media
**Role: AI Engineer | System: VARYNT Lead Qualification + Smart Response**

---

## Q1. System Architecture

The system is designed around a single principle: every lead that comes in should be understood, scored, and responded to without a human in the loop — but with enough transparency that a human can audit every decision.

**Input Layer**

Leads arrive from four sources: website forms, chat widgets, WhatsApp, and direct API calls. All four hit the same FastAPI endpoint. The public-facing endpoint (`/api/v1/leads/qualify/public`) is rate-limited and requires no auth — suitable for embedding in a frontend. The internal endpoint (`/api/v1/leads/qualify`) requires an API key and is used by CRM integrations and backend services.

Pydantic handles validation at the boundary. Email format, phone number structure, field length limits — all enforced before any processing starts. A bad request never reaches the ML layer.

**Classification Logic**

Classification is intentionally not done by an LLM. It uses a deterministic scoring engine that evaluates four signals:

- Budget (parsed from free text — handles "$5k", "50000", "five thousand")
- Timeline urgency ("ASAP" vs "3 months" vs "someday")
- Message intent (keyword matching across three intent tiers)
- Profile completeness (phone, company, budget, timeline present)

Each signal contributes a weighted score. Total out of 100. Hot ≥ 70, Warm ≥ 40, Cold below that. The thresholds are configurable via environment variables.

The reason for not using an LLM here is reliability. A scoring function always returns the same result for the same input. It's fast (sub-millisecond), free, and fully auditable. You can look at the breakdown and understand exactly why a lead was classified as warm.

**LLM Usage**

The LLM (Groq / Llama 3) is used only for response generation — the part where creativity and personalisation actually matter. It receives the lead's name, company, message, budget, timeline, and tier, and writes a reply in the appropriate tone. Hot leads get a direct, action-oriented response. Warm leads get value-first nurturing. Cold leads get educational content with no sales pressure.

**Storage**

Two stores run in parallel. SQLite (swappable to Postgres) holds the full lead record — every field, the classification breakdown, the AI response, and the next action. ChromaDB holds the vector embedding of each lead's message, used for semantic similarity search. Both writes happen after the response is generated and are non-blocking — a failure in either doesn't affect the API response.

**Queue / Async Handling**

The current implementation is synchronous within the request. The Groq call has a 10-second timeout. For higher throughput, the response generation and vector indexing steps are natural candidates for a task queue (ARQ or Celery). The architecture supports this — `process_lead` in `orchestrator.py` can be split into a sync classification step (returns immediately) and an async enrichment step (runs in background).

**Fallbacks**

Every external dependency has a fallback:
- Groq timeout or rate limit → pre-written tier-specific template response
- Redis down → rate limiting falls back to in-memory, cache and dedup disabled
- DB write fails → logged, response still returns to caller
- Vector index fails → logged, lead still saved to SQL

---

## Q2. Core Implementation — The Full AI Pipeline

The complete pipeline is implemented in `app/services/orchestrator.py`. Here's the flow with the actual code logic:

```
1. Receive LeadInput (validated by Pydantic)
2. Check Redis dedup — block if same email within 5 minutes
3. score_lead() → deterministic scoring → ClassificationResult (tier + score + breakdown)
4. Check Redis cache — if same email+message+tier seen before, skip Groq
5. generate_response() → Groq API call with tier-aware prompt → personalised reply
6. Cache the response in Redis (6h TTL)
7. Mark email as submitted in Redis (5min dedup window)
8. save_lead() → SQLite (async, non-blocking)
9. index_lead() → embed message → upsert to ChromaDB
10. Return LeadResponse with lead_id, tier, score, response, next_action
```

The scoring engine (`scoring.py`) is the most important piece to get right because it runs on every lead and its output drives everything downstream. It uses data-driven lookup tables rather than if/else chains — adding a new intent keyword or budget tier is a one-line change.

---

## Q3. Prompts and Output Quality

**Classification prompt**

Classification doesn't use a prompt — it uses the scoring engine. This is a deliberate choice. LLM-based classification introduces non-determinism, latency, and cost on every single lead. The scoring function is deterministic, instant, and produces an auditable breakdown. The trade-off is that it can miss nuance in unusual messages, but for the common cases it's more reliable than an LLM.

**Response generation prompt**

```
You are a sales rep for VARYNT, a digital growth agency.
Write a personalised reply to this lead.

Name: {name}
Company: {company}
Message: "{message}"
Budget: {budget}
Timeline: {timeline}
Tier: HOT (95/100)

Instructions: HOT lead — high intent, likely ready to buy. Be direct.
Acknowledge their need, confirm you can help, and propose a concrete
next step. Under 120 words.

Start with "Hi {name}," — no subject line.
```

**How outputs stay non-generic, non-hallucinated, and context-aware**

The prompt injects the lead's actual message verbatim. The model is responding to what the person said, not a summary of it. This forces specificity — the reply has to address the actual content.

The tier instruction constrains tone and length. A cold lead response cannot be pushy because the instruction explicitly says not to push for a sale. A hot lead response cannot be vague because the instruction says to propose a concrete next step.

Temperature is set to 0.7 — enough creativity to avoid robotic output, low enough to stay on-topic. Max tokens is capped at 300, which prevents the model from rambling.

Hallucination is controlled by what's not in the prompt. The model is not told anything about VARYNT's specific services, pricing, or case studies — so it can't fabricate them. It's told to acknowledge the lead's need and propose a next step, both of which are grounded in the input data.

---

## Q4. Edge Case and Failure Handling

**Low or garbage input**

Pydantic enforces `min_length=5` on the message field. A message like "hi" or "." is rejected with a 422 before any processing. Phone numbers are validated to contain only digits, plus signs, and hyphens. Email format is validated by the `EmailStr` type. None of this reaches the scoring engine or the LLM.

**Ambiguous leads**

A message like "I might be interested in something" scores low on intent (no high-intent keywords), low on budget (none provided), and low on completeness. It lands as Cold with a score around 15-20. The response is appropriately low-pressure — educational, no ask. This is the correct behaviour. Ambiguous leads should not be treated as warm just because we're unsure.

**Model failure**

The Groq call is wrapped in a try/except that catches `RateLimitError`, `APITimeoutError`, `APIError`, and a general `Exception`. Any of these triggers a fallback to a pre-written template. The template is tier-specific — a hot lead still gets a direct, action-oriented response, just not a personalised one. The caller receives a 200 either way. The failure is logged with the error type for monitoring.

**Timeout / API failure**

The Groq client is initialised with `timeout=10.0`. If the API doesn't respond in 10 seconds, `APITimeoutError` is raised and the fallback kicks in. This keeps the API response time bounded — a caller will never wait more than ~10 seconds for a response.

**Incorrect classification**

The scoring breakdown is returned in every response. A sales rep looking at a lead classified as Warm can see exactly why: budget score 10, timeline score 18, intent score 18, completeness 10. If the classification looks wrong, the breakdown tells you which signal was off. The thresholds (`hot_threshold`, `warm_threshold`) are environment variables — they can be tuned without a code change.

---

## Q5. Monitoring

**What to log**

Every lead gets a UUID at the start of processing. Every log line includes that ID. This means you can trace a single lead's journey through the entire pipeline — from receipt to classification to Groq call to DB write — by grepping one ID.

Key events logged:
- Lead received (source, email)
- Classification result (tier, score)
- Cache hit or miss
- Groq fallback triggered (with reason)
- DB write failure
- Vector index failure
- Duplicate blocked

**Metrics to track**

- Classification distribution over time (% hot/warm/cold). A sudden shift suggests either a change in lead quality or a bug in the scoring engine.
- Groq fallback rate. If this climbs above 5%, something is wrong with the API key, rate limits, or the Groq service.
- Response latency p50/p95/p99. The p95 should stay under 3 seconds. If it climbs, the Groq timeout is being hit frequently.
- Duplicate block rate. A spike here could mean a form is submitting twice on the frontend.
- Vector index count vs SQL record count. These should stay in sync. A growing gap means the indexing step is failing silently.

**Health endpoint**

`GET /health` returns Redis status, Redis version, and the number of vectors indexed. This is the first thing a monitoring system should check.

---

## Trade-offs

**Deterministic scoring vs LLM classification**

Using a scoring function instead of an LLM for classification means the system is fast, free, and auditable. The cost is that it can miss nuance — a lead who writes in a formal, understated style might score lower than their actual intent warrants. An LLM would catch this. The decision was made in favour of reliability and speed. If the scoring engine proves too blunt in production, the architecture supports swapping it out — the `score_lead()` function has a clean interface.

**Synchronous pipeline vs task queue**

Running everything in the request path keeps the architecture simple and the response consistent — you get the full result in one call. The cost is that the response time is bounded by the slowest step (Groq, ~300ms). Moving response generation to a background queue would make the API faster but require a polling or webhook mechanism for the caller. For the current use case, synchronous is the right default.

**SQLite vs Postgres**

SQLite requires zero infrastructure and works perfectly for development and low-traffic production. It doesn't handle concurrent writes well. The migration to Postgres is a one-line change in `DATABASE_URL` — the SQLAlchemy async layer abstracts the difference completely. The decision was to ship with SQLite and migrate when the write volume justifies it.

**Local embedding model vs API embeddings**

Running `all-MiniLM-L6-v2` locally means no per-call cost, no external dependency, and no data leaving the system. The model loads once and stays in memory. The cost is that the quality ceiling is lower than a hosted model like OpenAI's `text-embedding-3-large`. For semantic search over lead messages, the local model is more than sufficient.

---

*All code referenced in this document is implemented and passing a 14/14 automated test suite.*
*Stack: FastAPI · Groq (Llama 3) · ChromaDB · sentence-transformers · Redis · SQLite · slowapi*
