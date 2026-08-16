"""Structured I/O contracts for the triage agent and TAM summarizer.

Using Pydantic models (not free-form dicts) is what lets us validate LLM output
at the boundary, reject malformed generations before they hit a human agent or
a downstream API consumer, and keep the eval harness comparing apples to apples.
"""
from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class UrgencyTier(str, Enum):
    P1 = "P1"  # Full outage / security / all-hands blocked
    P2 = "P2"  # Significant degradation, workaround exists
    P3 = "P3"  # Standard issue, normal SLA
    P4 = "P4"  # Cosmetic / feature request / no urgency


class TicketInput(BaseModel):
    ticket_id: Optional[str] = None
    account_id: Optional[str] = None
    subject: str
    body: str
    product: Optional[str] = None


class KBMatch(BaseModel):
    doc_path: str
    doc_title: str
    matched_section: Optional[str] = None
    relevance_score: float = Field(ge=0.0, le=1.0)


class TriageResult(BaseModel):
    ticket_id: Optional[str]
    product_area: str
    issue_category: str
    urgency_tier: UrgencyTier
    urgency_reasoning: str
    sentiment: str
    pii_detected: bool
    kb_matches: List[KBMatch] = Field(default_factory=list)
    recommended_team: str
    draft_first_response: str
    prompt_version: str


class RiskSeverity(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class ChurnFlag(BaseModel):
    ticket_id: str
    reason: str
    severity: RiskSeverity = RiskSeverity.MEDIUM
    quote: str  # direct quote from the ticket body, required as justification


class AccountBrief(BaseModel):
    account_id: str
    account_name: str
    executive_summary: str
    health_score: int = Field(ge=0, le=100)
    open_risks: List[str]
    churn_flags: List[ChurnFlag]
    recommended_talking_points: List[str]
    tickets_considered: int
    prompt_version: str
