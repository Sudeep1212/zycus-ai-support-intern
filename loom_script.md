# Loom Walkthrough Script (target 5–6 min)

**0:00 – 0:30 — Intro**
"Hi, I'm Sudeep. This is my submission for the AI Engineer – Product Support
Intern take-home. I built a ticket triage agent, a TAM account summariser, an
eval harness, and a design note — all running fully offline by default, no API
key required, plus an optional LLM-enrichment path."

**0:30 – 1:30 — Architecture overview**
Share screen on `design_note.md` architecture diagram. Walk through: raw
ticket → PII redaction → rule-based classify → TF-IDF KB retrieval → templated
draft response → validated Pydantic output. Explain why deterministic-by-
default (auditable P1/P2 routing) with an LLM hook layered on top rather than
LLM-first.

**1:30 – 3:00 — Live demo: Task 1 (Triage)**
Run `uvicorn app.main:app --reload`, open `/docs`. POST a P1-style ticket
(SSO redirect loop) via Swagger UI. Show the structured response: category,
urgency + reasoning, KB match with relevance score, recommended team, draft
response. POST a second, low-urgency ticket to show the tier actually
changes. Point out `pii_detected` flag on a ticket containing an email.

**3:00 – 4:00 — Live demo: Task 2 (TAM brief)**
Hit `/accounts/ACC-001/brief`. Walk through executive summary, health score,
churn flags with direct quotes, and talking points. Re-run the same call to
show it's byte-identical (determinism requirement).

**4:00 – 4:45 — Eval harness**
Run `python -m eval.eval_harness`, show `eval_report.md` rendering — 12/12
cases, including one adversarial case per task (ambiguous ticket, unknown
account_id). Mention the CI workflow that runs this on every push.

**4:45 – 5:30 — Design note highlights**
Hit the top 3 points fast: failure modes (keyword coverage gaps → LLM
second-opinion path), latency/quality trade-off (TF-IDF + rules vs full LLM
call per ticket, and what changes under a hard latency constraint), PII
handling (redaction enforced in code before any external call).

**5:30 – 6:00 — Wrap**
Mention bonus items completed (Streamlit UI, streaming endpoint, GitHub
Actions CI, prompt versioning in `triage_agent.py`/`tam_summarizer.py`
docstrings). Thank Amit and close.
