# Design Note

## Architecture

```
                 ┌────────────────────┐
raw ticket ─────▶│  PII redaction pass │
                 └─────────┬──────────┘
                           ▼
                 ┌────────────────────┐      ┌───────────────────┐
                 │ rule-based classify │◀────▶│  TF-IDF KB retriever│
                 │ (category/urgency)  │      │  (chunked by ## hdr)│
                 └─────────┬──────────┘      └───────────────────┘
                           ▼
                 ┌────────────────────┐
                 │ templated response  │
                 │ drafting            │
                 └─────────┬──────────┘
                           ▼
                 TriageResult (Pydantic, validated)
```

The TAM summariser follows the same shape: structured account/ticket data →
deterministic health-score function → quote-grounded churn flagging →
template-composed executive summary → `AccountBrief` (Pydantic).

## Failure modes

1. **Keyword-based classifier misses novel phrasing.** A ticket describing a
   genuine P1 in language outside the seed signal list (e.g. "the whole
   platform is unusable for us right now" without the word "outage") would
   silently default to P3. *Detection*: track the P3-default rate in
   production dashboards — a sudden spike suggests vocabulary drift.
   *Mitigation*: the LLM-reasoning hook in `triage_agent.py` is the intended
   fix path — route the rule-based P3-defaults through a hosted judge model
   (e.g. a quantized Hermes/Llama-class model served via vLLM on an internal
   GPU node pool, or a hosted Claude/GPT call) as a second-opinion pass before
   they hit an agent's queue, rather than trusting keyword coverage alone.

2. **KB retriever returns a confidently-wrong match.** TF-IDF has no semantic
   understanding — "sync" in "data sync" and "sync" in an unrelated calendar
   context would score similarly if both existed in the corpus. *Detection*:
   log relevance_score distributions; a cluster of low-but-passing scores
   (0.08–0.15) is a leading indicator of near-miss matches. *Mitigation*: at
   corpus scale beyond a few hundred docs, swap in a sentence-transformer
   embedding model with a proper ANN index (FAISS or pgvector) behind the
   same `KBRetriever` interface — the retrieval call site doesn't change.

3. **Deterministic health score drifts from lived TAM judgment.** A
   rule-based formula (CSAT + P1/P2 counts + sentiment ratio) can't capture
   context a TAM has from calls or Slack threads. *Detection*: periodically
   sample briefs against TAM-assigned "gut-check" scores and track MAE.
   *Mitigation*: treat the computed score as a floor/starting point that TAMs
   can override with a logged reason, not a ground truth — and feed those
   overrides back as a lightweight fine-tuning/calibration signal over time.

## Latency vs quality trade-off

The concrete trade-off made here: **TF-IDF retrieval instead of embedding-based
semantic search**, and **rule-based classification instead of a full LLM call
per ticket**. This keeps p50 latency for `/triage` in the tens-of-milliseconds
range with zero external network hop, at the cost of missing paraphrased or
semantically-similar-but-lexically-different matches.

If latency were the hard constraint (e.g. this needed to sit in a real-time
chat-triage path serving thousands of concurrent agents), I would keep this
exact architecture as the fast path and add the LLM-enrichment pass as a fully
async, non-blocking step: the ticket gets an instant rule-based triage
response, and a richer LLM-reasoned classification streams in a few hundred ms
later to update the ticket if it disagrees — similar in spirit to a draft/
final response pattern rather than blocking the agent on a model call. On the
inference side, if usage justified self-hosting rather than API calls, that
would mean batched inference on a small pool of GPU nodes (e.g. an A100/H100
node group running vLLM with continuous batching against a mid-size
open-weight model, or a distilled/quantized variant) to keep tail latency
predictable under concurrent load, with a hosted frontier model reserved for
the harder second-opinion cases rather than every ticket.

## Data sensitivity

Ticket and account bodies frequently contain PII (emails, phone numbers,
sometimes payment-adjacent numbers). `app/utils.py::redact_pii` runs as a
mandatory pre-processing step **before** any text reaches a classification or
drafting function — this is enforced in code, not by convention, since
`triage_ticket()` and `summarize_account()` both redact before doing anything
else with the raw text. In the default `LLM_PROVIDER=none` mode nothing ever
leaves the process at all. If `LLM_PROVIDER` is set to an external API, only
the already-redacted text is sent, and `pii_detected` is surfaced in the
output so downstream systems (and auditors) have a record of when redaction
fired without needing to inspect the original content. A production version
would layer a proper NER-based PII model (e.g. Presidio) on top of the regex
pass for recall, and route through an internal LLM gateway with per-call
audit logging rather than calling provider APIs directly from application
code.

## Scaling to 10× ticket volume

At 5,000 tickets instead of 500, the two things that break first are:

1. **The KB retriever re-fits its TF-IDF matrix in-process at every service
   start** — fine for ~10 docs, but if the KB itself also grows 10×, startup
   latency and per-request `cosine_similarity` cost both grow linearly with
   corpus size. Fix: precompute and persist the vectorizer/matrix (or move to
   an indexed vector store) rather than rebuilding on every cold start.

2. **`summarize_account()` does an O(n) scan over the full tickets list on
   every call** rather than querying an indexed store by `account_id`. At
   500 tickets this is invisible; at 5,000+ with concurrent TAM requests it
   becomes a real bottleneck. Fix: move `data/*.json` into an actual database
   (Postgres) with an index on `account_id` and `created_at`, and add a thin
   caching layer (Redis) for recently-viewed account briefs, since QBR prep
   tends to be bursty and repeat-read-heavy for the same account within a
   short window.

More broadly, the FastAPI service itself is stateless and horizontally
scalable behind a load balancer without any code changes — the two items
above (KB indexing and data-store scan cost) are the actual bottlenecks, not
the request-handling layer.

## Addendum: why the LLM layer is optional and additive, not required

An earlier draft of this system routed every ticket through a live LLM call
for classification, with a `Field(...)`-required API key. That's a real
architectural risk worth naming explicitly: it means the service cannot
start at all without valid credentials, and "determinism" for a re-run
depends entirely on a cache being present rather than on the classification
logic itself being reproducible. The final design (`app/llm_gateway.py`,
`app/cache.py`) inverts that: rule-based classification is the source of
truth for category/urgency/team-routing/health-score in every mode, an LLM
call is purely an optional enrichment of free-text fields, and every
integration point (LLM call, semantic retrieval, Redis) degrades to a no-op
fallback on any failure rather than raising. Concretely, if this needed to
scale to real production load with the LLM enrichment path enabled, the
right home for that call is an async, non-blocking enrichment worker (or a
self-hosted vLLM deployment on a GPU node pool for cost/latency control at
volume) sitting behind a queue — not an inline synchronous call inside the
same request that decides paging severity.
