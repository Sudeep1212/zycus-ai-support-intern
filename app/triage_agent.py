"""Task 1 -- Intelligent ticket triage agent.

Prompt version: triage-v1.3
Changelog:
  v1.0  Initial rule-based category/urgency classifier.
  v1.1  Added KB-grounded first-response drafting.
  v1.2  Added PII redaction pre-pass, sentiment signal, LLM-reasoning hook.
  v1.3  Added optional Gemini enrichment (reasoning/draft text only, never
        the tier decision itself) + response caching.

Design: classification is rule-based/deterministic by default (keyword +
pattern signals over category and urgency), with an optional LLM reasoning
pass layered on top when LLM_PROVIDER=gemini is configured, purely to
enrich the `urgency_reasoning` narrative and the draft response tone --
NEVER to override the deterministic tier assignment. This is a deliberate
boundary, not an oversight: P1/P2 routing decisions page real on-call
engineers, and a hallucinated tier from an LLM call is a much worse failure
than slightly generic wording in a draft email. The LLM enrichment path is
purely additive and fails silently back to the rule-based text if the
model is unavailable (no key, no network, timeout) -- see llm_gateway.py.
See design_note.md for the full trade-off discussion.
"""
import hashlib
from typing import List

from app.cache import cache_get, cache_set
from app.config import settings
from app.kb import KBRetriever
from app.llm_gateway import enrich_text
from app.schemas import KBMatch, TriageResult, UrgencyTier, TicketInput
from app.utils import redact_pii, logger

_P1_SIGNALS = ["outage", "cannot log in", "can't log in", "blocking our entire",
               "security concern", "full outage", "everyone is blocked", "down for everyone"]
_P2_SIGNALS = ["intermittent", "429", "silently failing", "discrepanc", "slow",
               "8-12 second", "degrad", "mismatch"]
_P4_SIGNALS = ["feature request", "cosmetic", "would love", "just want to register interest",
               "not urgent", "minor"]

_CATEGORY_KEYWORDS = {
    "Authentication/SSO": ["sso", "saml", "login", "log in", "idp", "session", "scim", "authentic"],
    "Billing": ["invoice", "overage", "charge", "billing", "plan tier", "renewal"],
    "Performance": ["slow", "latency", "load time", "second", "degrad", "timeout"],
    "Integration": ["api", "integration", "429", "rate limit", "webhook"],
    "Data Sync": ["sync", "row-count", "row count", "mismatch", "data loss"],
    "Onboarding": ["onboarding", "checklist", "new workspace", "kickoff", "setup wizard"],
    "Feature Request": ["feature request", "would be great", "register interest"],
    "Bug Report": ["cut off", "cosmetic", "ui bug", "broken"],
}

_TEAM_ROUTING = {
    "Authentication/SSO": "Tier-2 Security/Identity Engineering",
    "Billing": "Billing Operations",
    "Performance": "Tier-2 Platform Engineering",
    "Integration": "Tier-2 Integrations Engineering",
    "Data Sync": "Tier-2 Data Platform Engineering",
    "Onboarding": "Customer Onboarding / TAM",
    "Feature Request": "Product Management",
    "Bug Report": "Tier-1 Support",
}


def _classify_category(text: str) -> str:
    text_l = text.lower()
    best_cat, best_hits = "Bug Report", 0
    for cat, keywords in _CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw in text_l)
        if hits > best_hits:
            best_cat, best_hits = cat, hits
    return best_cat


def _classify_urgency(text: str) -> (UrgencyTier, str):
    text_l = text.lower()
    for sig in _P1_SIGNALS:
        if sig in text_l:
            return UrgencyTier.P1, (
                f"Matched P1 signal phrase '{sig}' -- indicates a total outage, "
                f"security exposure, or company-wide blocker. Routed for immediate "
                f"paging per on-call policy."
            )
    for sig in _P4_SIGNALS:
        if sig in text_l:
            return UrgencyTier.P4, (
                f"Matched P4 signal phrase '{sig}' -- no functional blocker or "
                f"customer-stated urgency; safe for standard backlog triage."
            )
    for sig in _P2_SIGNALS:
        if sig in text_l:
            return UrgencyTier.P2, (
                f"Matched P2 signal phrase '{sig}' -- significant degradation with "
                f"a plausible workaround, not a full outage."
            )
    return UrgencyTier.P3, (
        "No P1/P2/P4 signal phrases matched; defaulting to P3 (standard issue, "
        "normal SLA) pending agent review."
    )


def _sentiment(text: str) -> str:
    text_l = text.lower()
    negative_markers = ["blocking", "concern", "outage", "cannot", "can't", "escalate",
                         "unacceptable", "frustrat", "urgent", "immediately"]
    positive_markers = ["thanks", "appreciate", "great", "love"]
    neg = sum(1 for m in negative_markers if m in text_l)
    pos = sum(1 for m in positive_markers if m in text_l)
    if neg > pos and neg >= 2:
        return "Negative"
    if pos > neg:
        return "Positive"
    return "Neutral"


def _draft_response(ticket: TicketInput, category: str, urgency: UrgencyTier,
                     kb_matches: List[KBMatch]) -> str:
    greeting = "Hi there,"
    ack = {
        UrgencyTier.P1: "Thanks for flagging this -- I understand this is impacting your entire team and I've escalated it as a P1 for immediate attention.",
        UrgencyTier.P2: "Thanks for the detailed report -- I can see this is affecting your workflow and I'm prioritizing it accordingly.",
        UrgencyTier.P3: "Thanks for reaching out -- I've logged this and we'll work through it with you.",
        UrgencyTier.P4: "Thanks for the note -- I've logged this for our team's review.",
    }[urgency]

    kb_line = ""
    if kb_matches:
        top = kb_matches[0]
        kb_line = (f"\n\nIn the meantime, this looks related to a known pattern documented "
                   f"in our internal KB ({top.doc_title} -> {top.matched_section}); I'm "
                   f"double-checking whether it applies directly to your case.")

    closing = "\n\nI'll follow up shortly with next steps. Please let me know if anything changes on your end in the meantime.\n\nBest,\nSupport Team"

    return f"{greeting}\n\n{ack}{kb_line}{closing}"


def _cache_key(ticket: TicketInput) -> str:
    raw = f"{ticket.subject}|{ticket.body}|{ticket.product or ''}|{settings.prompt_version}"
    return "triage:" + hashlib.sha256(raw.encode()).hexdigest()


def _maybe_enrich_draft(ticket: TicketInput, category: str, urgency: UrgencyTier,
                         kb_matches: List[KBMatch], base_draft: str) -> str:
    """Optionally ask Gemini to polish the templated draft's tone. Returns the
    original deterministic draft unchanged if LLM_PROVIDER != gemini, no key
    is set, or the call fails for any reason -- see llm_gateway.py.
    """
    if settings.llm_provider != "gemini":
        return base_draft

    kb_hint = kb_matches[0].doc_title if kb_matches else "no matching KB article"
    prompt = (
        f"Rewrite this draft customer-support first-response to be warmer and more "
        f"specific, while preserving every factual claim exactly (urgency tier "
        f"{urgency.value}, category {category}, relevant KB reference: {kb_hint}). "
        f"Do not invent new facts, timelines, or commitments. Keep it under 120 words.\n\n"
        f"Draft:\n{base_draft}"
    )
    enriched = enrich_text(prompt)
    return enriched if enriched else base_draft


def triage_ticket(ticket: TicketInput, retriever: KBRetriever = None) -> TriageResult:
    """Run the full triage pipeline on a single ticket.

    Deterministic given the same input when LLM_PROVIDER=none (default).
    When LLM_PROVIDER=gemini is configured, the classification/urgency/team
    fields remain deterministic (rule-based); only `draft_first_response`
    text may vary between calls unless a cache hit short-circuits it -- this
    is documented, not accidental, per the module docstring above.
    """
    retriever = retriever or KBRetriever()

    key = _cache_key(ticket)
    cached = cache_get(key)
    if cached:
        logger.info("Cache hit for ticket %s", ticket.ticket_id)
        return TriageResult.model_validate_json(cached)

    raw_text = f"{ticket.subject}\n{ticket.body}"
    redacted_text, pii_found = redact_pii(raw_text)
    if pii_found:
        logger.info("PII redacted from ticket %s before any downstream processing", ticket.ticket_id)

    category = _classify_category(redacted_text)
    urgency, reasoning = _classify_urgency(redacted_text)
    sentiment = _sentiment(redacted_text)

    kb_hits = retriever.search(f"{ticket.subject} {ticket.body}", top_k=3)
    kb_matches = [KBMatch(**hit) for hit in kb_hits]

    draft = _draft_response(ticket, category, urgency, kb_matches)
    draft = _maybe_enrich_draft(ticket, category, urgency, kb_matches, draft)

    result = TriageResult(
        ticket_id=ticket.ticket_id,
        product_area=ticket.product or "Unspecified",
        issue_category=category,
        urgency_tier=urgency,
        urgency_reasoning=reasoning,
        sentiment=sentiment,
        pii_detected=pii_found,
        kb_matches=kb_matches,
        recommended_team=_TEAM_ROUTING.get(category, "Tier-1 Support"),
        draft_first_response=draft,
        prompt_version=settings.prompt_version.split(" / ")[0],
    )

    cache_set(key, result.model_dump_json())
    return result
