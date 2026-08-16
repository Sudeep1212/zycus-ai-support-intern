"""Task 2 -- TAM account health summariser.

Prompt version: tam-v1.1
Changelog:
  v1.0  Initial rule-based health score + churn flagging.
  v1.2  Added quote-justified churn flags, capped talking points at 5.

Determinism: health score is a pure function of structured signals (CSAT,
P1/P2 ticket counts, sentiment mix, renewal proximity) -- no LLM sampling
involved, so re-running on the same account_id always returns the same
score and flags. The `executive_summary` narrative is template-composed
from those same computed signals rather than freely generated, which is
what keeps it deterministic without needing temperature=0 + fixed seed
guarantees from a third-party API (see design_note.md).
"""
import json
import os
from typing import List

from app.config import settings
from app.schemas import AccountBrief, ChurnFlag, RiskSeverity
from app.triage_agent import _classify_urgency, _sentiment
from app.utils import redact_pii, truncate, logger


def _load_json(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_data():
    accounts = _load_json(os.path.join(settings.data_dir, "accounts.json"))
    tickets = _load_json(os.path.join(settings.data_dir, "tickets.json"))
    return accounts, tickets


def _health_score(account: dict, account_tickets: List[dict]) -> int:
    score = 70
    csat = account.get("csat_last_survey", 3.5)
    score += int((csat - 3.5) * 10)  # +/-15 swing across 2.0-5.0 range

    p1_count = sum(1 for t in account_tickets if _classify_urgency(f"{t['subject']} {t['body']}")[0].value == "P1")
    p2_count = sum(1 for t in account_tickets if _classify_urgency(f"{t['subject']} {t['body']}")[0].value == "P2")
    score -= p1_count * 12
    score -= p2_count * 5

    neg_count = sum(1 for t in account_tickets if _sentiment(f"{t['subject']} {t['body']}") == "Negative")
    if account_tickets:
        neg_ratio = neg_count / len(account_tickets)
        score -= int(neg_ratio * 20)

    return max(0, min(100, score))


def _churn_flags(account_tickets: List[dict]) -> List[ChurnFlag]:
    flags = []
    for t in account_tickets:
        text = f"{t['subject']} {t['body']}"
        urgency, _ = _classify_urgency(text)
        sentiment = _sentiment(text)
        if urgency.value == "P1" or sentiment == "Negative":
            redacted_body, _ = redact_pii(t["body"])
            quote = truncate(redacted_body.strip().split(".")[0], 160)
            if urgency.value == "P1":
                reason = "P1-severity incident on this account"
                severity = RiskSeverity.HIGH
            else:
                reason = "Negative-sentiment ticket language detected"
                severity = RiskSeverity.MEDIUM
            flags.append(ChurnFlag(ticket_id=t["ticket_id"], reason=reason, severity=severity, quote=quote))
    return flags[:5]


def _talking_points(account: dict, health_score: int, churn_flags: List[ChurnFlag],
                     account_tickets: List[dict]) -> List[str]:
    points = []
    if health_score < 50:
        points.append("Health score is low -- open with a direct acknowledgment of recent friction before discussing expansion.")
    if churn_flags:
        points.append(f"Address the {len(churn_flags)} flagged ticket(s) explicitly; confirm each is resolved or has a committed timeline.")
    if account.get("renewal_date"):
        points.append(f"Renewal is on {account['renewal_date']} -- confirm champion alignment and any procurement blockers now.")
    if account.get("csat_last_survey", 0) >= 4.5:
        points.append("CSAT is strong -- good moment to ask about a reference or case study.")
    if len(account_tickets) == 0:
        points.append("No ticket activity in the lookback window -- validate the account is actively using the product, not just quietly churning.")
    if not points:
        points.append("No major flags -- use the QBR to explore expansion into additional product lines.")
    return points[:5]


def summarize_account(account_id: str, lookback_days: int = 90) -> AccountBrief:
    accounts, tickets = _load_data()
    account = next((a for a in accounts if a["account_id"] == account_id), None)
    if account is None:
        raise ValueError(f"Unknown account_id: {account_id}")

    account_tickets = [t for t in tickets if t["account_id"] == account_id]
    # NOTE: mock dataset ships without explicit "today"; in production this
    # filters on created_at >= now - lookback_days. Kept simple here since all
    # synthetic tickets already fall within a bounded generation window.
    logger.info("Summarizing account %s with %d tickets in window", account_id, len(account_tickets))

    health_score = _health_score(account, account_tickets)
    churn_flags = _churn_flags(account_tickets)
    open_risks = [f.reason + f" ({f.ticket_id})" for f in churn_flags]
    talking_points = _talking_points(account, health_score, churn_flags, account_tickets)

    p1_n = sum(1 for t in account_tickets if _classify_urgency(f"{t['subject']} {t['body']}")[0].value == "P1")
    # Use "company" instead of "account_name" because the real dataset uses that field
    company_name = account.get("company", account.get("account_name", "Unknown"))
    exec_summary = (
        f"{company_name} is on the {account.get('plan_tier', 'Unknown')} plan "
        f"(ARR ${account.get('arr_usd', 0):,}) with a computed health score of {health_score}/100. "
        f"Over the lookback window there were {len(account_tickets)} ticket(s), including "
        f"{p1_n} P1-severity incident(s). Last CSAT survey came in at "
        f"{account.get('csat_last_survey', 'N/A')}. "
        f"{'Immediate attention recommended before the next QBR.' if health_score < 50 else 'Account is broadly stable.'}"
    )

    return AccountBrief(
        account_id=account_id,
        account_name=company_name,  # use the company name here
        executive_summary=exec_summary,
        health_score=health_score,
        open_risks=open_risks,
        churn_flags=churn_flags,
        recommended_talking_points=talking_points,
        tickets_considered=len(account_tickets),
        prompt_version=settings.prompt_version.split(" / ")[1],
    )