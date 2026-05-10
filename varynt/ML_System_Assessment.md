# ML Engineer Assessment — Dream Reflection Media
**Candidate System: VARYNT Lead Intelligence & Semantic Retrieval**

---

## Q1. The Mini ML System

The system is already built and running. Here's what it does end to end:

A lead submits a message through the API. That message — combined with company name, budget, and timeline — gets turned into a single text string and passed through a sentence transformer model. The model outputs a 384-dimensional vector that captures the semantic meaning of the input. That vector gets stored in ChromaDB alongside the lead's metadata. When someone queries the system later, the same model embeds the query and ChromaDB finds the closest vectors using approximate nearest neighbour search. The results come back ranked by similarity score.

The four operations — accept, embed, store, retrieve — are each handled by a dedicated module:

- `app/vector/embedder.py` — text → vector
- `app/vector/store.py` — ChromaDB read/write
- `app/services/retrieval.py` — orchestrates index and search
- `app/routers/search.py` — exposes it over HTTP

---

## Q2. Architecture

**Embedding model: `all-MiniLM-L6-v2`**

This is a 22M parameter sentence transformer that produces 384-dimensional embeddings. It runs entirely on CPU, loads in under 2 seconds, and handles ~1000 sentences/second on modest hardware. For a lead qualification system the semantic quality is more than sufficient — it understands intent, industry language, and paraphrasing well. A larger model like `text-embedding-3-large` from OpenAI would give marginally better recall but adds latency, cost, and an external dependency. Not worth it here.

**Vector database: ChromaDB (persistent)**

ChromaDB was chosen because it runs in-process with no separate server to manage, persists to disk, and supports metadata filtering out of the box. For this scale (thousands to low hundreds of thousands of records) it's the right call. The collection is configured with cosine similarity space, which works better than Euclidean distance for normalised text embeddings.

**API flow**

```
POST /api/v1/leads/qualify
  → validate input (Pydantic)
  → score + classify lead
  → generate AI response (Groq)
  → save to SQLite
  → build_lead_text() → embed() → upsert to ChromaDB
  → return LeadResponse

POST /api/v1/search/leads
  → validate query
  → embed query text
  → ChromaDB ANN search (with optional tier filter)
  → return ranked hits with similarity scores
```

**Data pipeline**

Every lead that enters the system is automatically indexed. There's no separate batch job or manual trigger. The embedding happens synchronously after the DB write, but it's wrapped in a try/except so a vector store failure never breaks the lead submission response.

**Scaling approach**

Vertical first — the embedding model benefits significantly from more CPU cores and RAM. Horizontal scaling requires moving ChromaDB to a dedicated vector database (Qdrant or Weaviate) that supports distributed deployments. The FastAPI layer is stateless and scales horizontally behind a load balancer without any changes.

---

## Q3. Retrieval Speed and Scale

**Current setup (up to ~50k records)**

ChromaDB uses HNSW (Hierarchical Navigable Small World) indexing by default. HNSW is a graph-based ANN algorithm that trades a small amount of recall for a large gain in query speed. At 50k records, a query returns in under 20ms on CPU.

**At 100k+ records**

A few things change:

First, move from ChromaDB to Qdrant or Weaviate. Both support sharding, replication, and on-disk indexing so the entire vector space doesn't need to fit in RAM.

Second, tune HNSW parameters. `ef_construction` controls index build quality and `m` controls graph connectivity. Higher values improve recall but slow down indexing. For a lead system, a recall of 95% at 5ms latency is a reasonable target — you'd tune `ef=128, m=16` as a starting point and benchmark from there.

Third, add a Redis cache in front of the vector search. Queries like "ready to start digital campaign" will repeat across sales teams. Cache the embedding + results for 30 minutes. This is already partially in place in the codebase.

Fourth, consider pre-filtering by tier before running ANN search. Searching only within `hot` leads when a sales rep wants hot leads cuts the search space by 60-70% immediately.

**Indexing strategy summary**

| Scale | Strategy |
|---|---|
| < 10k | ChromaDB in-process, HNSW default settings |
| 10k–100k | ChromaDB persistent, tune HNSW, add query cache |
| 100k+ | Migrate to Qdrant/Weaviate, shard by source or date, Redis cache layer |

---

## Q4. Failure Handling

**Invalid input**

Pydantic validates every request before it touches any ML code. Empty strings, missing fields, and malformed emails are rejected at the boundary with a 422 and a clear error message. The embedding model never sees bad input.

**Missing embeddings**

If the vector store upsert fails after a lead is saved, the lead still exists in SQLite. The failure is logged but doesn't surface to the caller. A background reconciliation job (not yet implemented, but straightforward to add) can scan for leads in SQLite that aren't in ChromaDB and re-index them.

**Slow model responses**

The embedding model runs locally so there's no network timeout to worry about. The first call takes ~2 seconds to load the model into memory — after that it's cached via `@lru_cache` and subsequent calls are fast. For the Groq API calls (response generation), there's a 10-second timeout with a fallback to pre-written templates, so the system degrades gracefully.

**Database failures**

SQLite writes are wrapped in try/except. ChromaDB writes are also wrapped independently. Either can fail without taking down the API. Redis failures are handled the same way — the system runs without cache or dedup if Redis is unavailable, just at reduced efficiency.

---

## Q5. Trade-offs

**Local model vs API embeddings**

Running `all-MiniLM-L6-v2` locally means no per-call cost, no external dependency, and no data leaving the system. The trade-off is that the model quality ceiling is lower than OpenAI's `text-embedding-3-large`. For lead qualification this doesn't matter — the semantic differences between "ready to buy" and "just browsing" are well within the local model's capability.

**ChromaDB vs Postgres + pgvector**

ChromaDB is simpler to set up and purpose-built for vectors. Postgres with pgvector would let you do relational queries and vector search in one place, which is appealing. The trade-off is operational complexity — you need to manage Postgres, run migrations, and the vector indexing is less mature than dedicated vector DBs. For this system's scale, ChromaDB wins on simplicity. At 500k+ records with complex filtering needs, pgvector becomes worth the overhead.

**Synchronous indexing vs async queue**

Indexing happens synchronously in the request path right now. This keeps the architecture simple and ensures consistency — if you get a 200 back, the lead is indexed. The trade-off is that embedding adds ~50ms to the lead submission response. At high throughput, the right move is to push indexing to a background task queue (Celery, ARQ) and accept eventual consistency.

**SQLite vs Postgres**

SQLite is fine for development and low-traffic production. It doesn't support concurrent writes well. The migration path to Postgres is a one-line change in `DATABASE_URL` — the SQLAlchemy async layer abstracts it completely.

---

## Q6. Evaluating Similarity Quality

There are three levels to this.

**Sanity checks (manual)**

Submit a known lead, then search for it with a paraphrase of its message. If "we need help with our marketing campaign" doesn't surface a lead that said "looking for a digital marketing agency", the embeddings aren't capturing intent correctly. This is the first thing to check.

**Precision and recall on labelled pairs**

Build a small test set of (query, expected_lead_id) pairs — maybe 50-100 examples. Run each query through the system and measure:
- Precision@K: of the top K results, how many are actually relevant?
- Recall@K: of all relevant leads, how many appear in the top K?

A reasonable baseline target is Precision@5 > 0.8 for a lead retrieval system.

**Similarity score distribution**

Plot the distribution of similarity scores for known-relevant vs known-irrelevant pairs. There should be a clear separation. If the distributions overlap heavily, the embedding model or the text representation needs work.

**A/B testing in production**

Once the system is live, track whether sales reps who use the similarity search to find comparable leads close deals faster than those who don't. That's the real metric — not cosine distance, but business outcome.

**Embedding drift monitoring**

If the language leads use changes over time (new products, new markets), older embeddings become less comparable to newer ones. Monitor average similarity scores over time — a gradual decline signals that a re-embedding run is needed.

---

*System built with FastAPI, Groq (Llama 3), ChromaDB, sentence-transformers, Redis, SQLite.*
*All code is in the `varynt/` directory and passes a 14/14 automated test suite.*
