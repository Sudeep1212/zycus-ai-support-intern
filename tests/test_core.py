import sys
sys.path.insert(0, ".")

from app.schemas import TicketInput
from app.triage_agent import triage_ticket
from app.tam_summarizer import summarize_account
from app.utils import redact_pii

# ─── REAL ACCOUNT IDs FROM YOUR DATASET ────────────────────────────
# These exist in data/accounts.json
VALID_ACCOUNT_ID = "ACC-3336"      # At‑risk account with tickets
HEALTHY_ACCOUNT_ID = "ACC-3033"    # Healthy account
NEW_ACCOUNT_ID = "ACC-7893"        # New account
# ─────────────────────────────────────────────────────────────────────


def test_pii_redaction_email():
    text, found = redact_pii("reach me at jane.doe@example.com please")
    assert found is True
    assert "jane.doe@example.com" not in text
    assert "[REDACTED_EMAIL]" in text


def test_pii_redaction_clean_text():
    text, found = redact_pii("the sync job failed at midnight")
    assert found is False
    assert text == "the sync job failed at midnight"


def test_triage_p1_outage_detected():
    t = TicketInput(subject="Total outage", body="Nobody at our company can log in, full outage, everyone blocked.")
    result = triage_ticket(t)
    assert result.urgency_tier.value == "P1"
    assert result.issue_category == "Authentication/SSO"


def test_triage_returns_kb_matches_for_known_pattern():
    t = TicketInput(subject="SSO redirect loop", body="Redirect loop after IdP certificate rotation.")
    result = triage_ticket(t)
    assert len(result.kb_matches) > 0
    assert "authentication-sso" in result.kb_matches[0].doc_path


def test_triage_is_deterministic():
    t = TicketInput(subject="Billing question", body="Unexpected overage charge on our invoice.")
    r1 = triage_ticket(t)
    r2 = triage_ticket(t)
    assert r1.model_dump() == r2.model_dump()


def test_tam_summary_deterministic():
    # Use a real account ID that exists in your data
    b1 = summarize_account(VALID_ACCOUNT_ID)
    b2 = summarize_account(VALID_ACCOUNT_ID)
    assert b1.model_dump() == b2.model_dump()


def test_tam_summary_unknown_account_raises():
    import pytest
    with __import__("pytest").raises(ValueError):
        summarize_account("ACC-999")


def test_tam_churn_flags_have_quotes():
    brief = summarize_account(VALID_ACCOUNT_ID)
    for flag in brief.churn_flags:
        assert len(flag.quote.strip()) > 0


def test_llm_gateway_never_raises_without_key():
    from app.llm_gateway import enrich_text
    assert enrich_text("does this crash?") is None


def test_cache_roundtrip_memory_backend():
    from app.cache import cache_get, cache_set
    cache_set("test:key:1", "hello")
    assert cache_get("test:key:1") == "hello"


def test_triage_cache_hit_returns_identical_result():
    t = TicketInput(ticket_id="TKT-CACHE", subject="Billing question", body="Unexpected overage charge.")
    r1 = triage_ticket(t)
    r2 = triage_ticket(t)  # should hit cache on second call
    assert r1.model_dump() == r2.model_dump()


def test_churn_flag_has_severity():
    brief = summarize_account(VALID_ACCOUNT_ID)
    for flag in brief.churn_flags:
        assert flag.severity.value in ("HIGH", "MEDIUM", "LOW")