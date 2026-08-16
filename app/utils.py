"""Shared utilities: PII redaction, logging, small text helpers.

PII redaction runs BEFORE any text is handed to an external LLM API call
(see design_note.md, "Data sensitivity"). It is regex-based here for
determinism and zero external dependencies; a production system would layer
a proper NER model (e.g. Presidio) on top for recall, keeping this regex pass
as a fast, dependency-free first line of defense.
"""
import logging
import re
from typing import Tuple

logger = logging.getLogger("zycus_ai")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
_PHONE_RE = re.compile(r"(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}")
_CC_RE = re.compile(r"\b(?:\d[ -]*?){13,16}\b")


def redact_pii(text: str) -> Tuple[str, bool]:
    """Redact emails, phone numbers, and credit-card-like sequences.

    Returns (redacted_text, pii_was_found). Detection state is surfaced in
    TriageResult.pii_detected so downstream systems / auditors can see when
    redaction fired without needing to inspect raw content.
    """
    found = False
    redacted = text

    if _EMAIL_RE.search(redacted):
        found = True
        redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", redacted)
    if _PHONE_RE.search(redacted):
        found = True
        redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)
    if _CC_RE.search(redacted):
        found = True
        redacted = _CC_RE.sub("[REDACTED_NUMBER]", redacted)

    return redacted, found


def truncate(text: str, max_len: int = 240) -> str:
    return text if len(text) <= max_len else text[: max_len - 1].rstrip() + "…"
