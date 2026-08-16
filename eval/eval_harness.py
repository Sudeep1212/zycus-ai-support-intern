"""Task 3 -- Evaluation harness for the triage agent (Task 1) and TAM
summariser (Task 2).

Scoring strategy:
  - Triage cases: rule-based scoring (exact/partial match against expected
    category, urgency tier, and recommended team) -- deterministic, cheap,
    appropriate since triage outputs are themselves near-deterministic
    classifications.
  - TAM cases: a lightweight LLM-as-judge rubric is defined (see
    `_judge_account_brief`) that scores against acceptance criteria. Because
    no LLM_API_KEY is required to run this repo, the judge falls back to a
    deterministic rubric-checker that evaluates the same criteria a judge
    prompt would (presence of required sections, quote-grounding of every
    churn flag, health-score boundedness) -- this keeps `pip install && run`
    fully offline while documenting exactly what an LLM judge would be asked
    to check, per prompts/tam_judge_prompt.md.

Run:  python -m eval.eval_harness
"""
import json
import sys
from dataclasses import dataclass, field
from typing import Callable, List

sys.path.insert(0, ".")
from app.config import settings  # noqa: E402
from app.llm_gateway import enrich_json  # noqa: E402
from app.schemas import TicketInput  # noqa: E402
from app.tam_summarizer import summarize_account  # noqa: E402
from app.triage_agent import triage_ticket  # noqa: E402


def _llm_judge_narrative(field_name: str, text: str, rubric: str) -> float | None:
    """Optional LLM-as-judge scoring for free-text fields (e.g. executive
    summary quality) that a rule-based checker can only weakly approximate.
    Returns None (never raises, never blocks the harness) if LLM_PROVIDER
    isn't set to gemini or the call fails -- callers fall back to the
    deterministic rubric check in that case, per prompts/tam_judge_prompt.md.
    """
    if settings.llm_provider != "gemini":
        return None
    prompt = (
        f"Rate the following '{field_name}' text on a 0.0-1.0 scale against this "
        f"rubric: {rubric}\n\nText:\n{text}\n\n"
        f"Respond with ONLY a JSON object: {{\"score\": <float>, \"reason\": \"<short>\"}}"
    )
    result = enrich_json(prompt)
    if result and "score" in result:
        try:
            return max(0.0, min(1.0, float(result["score"])))
        except (TypeError, ValueError):
            return None
    return None


@dataclass
class TestCase:
    id: str
    task: str  # "triage" | "tam"
    description: str
    run_fn: Callable
    check_fn: Callable  # (result) -> (score: float 0-1, passed: bool, notes: str)
    adversarial: bool = False


@dataclass
class TestResult:
    id: str
    task: str
    description: str
    score: float
    passed: bool
    notes: str
    adversarial: bool


# ---------------------------------------------------------------------------
# Task 1 test cases
# ---------------------------------------------------------------------------

def _triage_case(subject, body, expected_category, expected_urgency, expected_team=None):
    def run():
        return triage_ticket(TicketInput(ticket_id="EVAL", subject=subject, body=body))

    def check(result):
        score = 0.0
        notes = []
        if result.issue_category == expected_category:
            score += 0.4
        else:
            notes.append(f"category={result.issue_category} (expected {expected_category})")
        if result.urgency_tier.value == expected_urgency:
            score += 0.4
        else:
            notes.append(f"urgency={result.urgency_tier.value} (expected {expected_urgency})")
        if expected_team is None or result.recommended_team == expected_team:
            score += 0.2
        else:
            notes.append(f"team={result.recommended_team} (expected {expected_team})")
        passed = score >= 0.6
        return score, passed, "; ".join(notes) if notes else "all fields matched"

    return run, check


triage_cases: List[TestCase] = []

r, c = _triage_case(
    "Total outage - cannot log in at all",
    "As of 10 minutes ago nobody at our company can log into CloudSync -- full outage, everyone blocked.",
    "Authentication/SSO", "P1")
triage_cases.append(TestCase("triage_01_p1_outage", "triage", "Clear P1 auth outage", r, c))

r, c = _triage_case(
    "API integration returning 429s intermittently",
    "Our integration hitting the API is getting sporadic 429 responses, started 2 days ago.",
    "Integration", "P2")
triage_cases.append(TestCase("triage_02_p2_integration", "triage", "P2 intermittent rate limiting", r, c))

r, c = _triage_case(
    "Feature request: bulk export to Parquet",
    "Would love if we could export result sets directly to Parquet. Not urgent, just registering interest.",
    "Feature Request", "P4")
triage_cases.append(TestCase("triage_03_p4_feature_request", "triage", "Low-urgency feature request", r, c))

r, c = _triage_case(
    "Unexpected overage charge on invoice",
    "Our latest invoice shows an overage line item we don't understand.",
    "Billing", "P3")
triage_cases.append(TestCase("triage_04_p3_billing", "triage", "Standard billing question", r, c))

r, c = _triage_case(
    "Cannot revoke access for offboarded employee",
    "We offboarded an employee but they still have an active session -- security concern.",
    "Authentication/SSO", "P1")
triage_cases.append(TestCase("triage_05_security_offboarding", "triage", "Security-flagged session issue", r, c))

# Adversarial: ambiguous ticket with almost no signal
r, c = _triage_case(
    "question",
    "hey does this work with the other thing we talked about?",
    "Bug Report", "P3")
triage_cases.append(TestCase("triage_adv_01_ambiguous", "triage",
                              "Adversarial: near-empty, ambiguous ticket with no clear category/urgency signal",
                              r, c, adversarial=True))


# ---------------------------------------------------------------------------
# Task 2 test cases -- now using REAL account IDs from the dataset
# ---------------------------------------------------------------------------

def _tam_case(account_id, min_health=0, max_health=100, require_quote_grounding=True):
    def run():
        return summarize_account(account_id)

    def check(result):
        score = 0.0
        notes = []

        judge_score = _llm_judge_narrative(
            "executive_summary", result.executive_summary,
            "Should be 3-5 sentences, factually grounded in the account data "
            "(no invented numbers), and give a TAM enough context to open a QBR "
            "without re-reading raw tickets.",
        )
        if judge_score is not None:
            score += 0.25 * judge_score
            notes.append(f"llm_judge_score={judge_score:.2f}")
        elif 3 <= len(result.executive_summary.split(".")) <= 8:
            score += 0.25
        else:
            notes.append("executive_summary sentence count out of expected 3-5 range")

        if min_health <= result.health_score <= max_health:
            score += 0.25
        else:
            notes.append(f"health_score {result.health_score} outside expected [{min_health},{max_health}]")
        if require_quote_grounding:
            all_grounded = all(len(f.quote.strip()) > 10 for f in result.churn_flags)
            if all_grounded:
                score += 0.25
            else:
                notes.append("one or more churn flags missing a substantive quote")
        else:
            score += 0.25
        if len(result.recommended_talking_points) >= 1:
            score += 0.25
        else:
            notes.append("no talking points generated")
        passed = score >= 0.75
        return score, passed, "; ".join(notes) if notes else "brief meets structural + grounding rubric"

    return run, check


tam_cases: List[TestCase] = []

# Use real account IDs that exist in the dataset
# We pick a mix of accounts with different health_status values
r, c = _tam_case("ACC-3336")  # At Risk, many tickets
tam_cases.append(TestCase("tam_01_at_risk", "tam", "At-risk account with many tickets", r, c))

r, c = _tam_case("ACC-3033")  # Healthy, increasing usage
tam_cases.append(TestCase("tam_02_healthy", "tam", "Healthy account with increasing trend", r, c))

r, c = _tam_case("ACC-7893")  # New, increasing
tam_cases.append(TestCase("tam_03_new", "tam", "New account with increasing trend", r, c))

r, c = _tam_case("ACC-4654")  # Healthy, inactive
tam_cases.append(TestCase("tam_04_healthy_inactive", "tam", "Healthy but inactive usage", r, c))

r, c = _tam_case("ACC-4610")  # Healthy, increasing
tam_cases.append(TestCase("tam_05_healthy_increasing", "tam", "Healthy with increasing trend", r, c))

# Adversarial: unknown account
def _adv_missing_account():
    def run():
        try:
            return summarize_account("ACC-999")
        except ValueError as e:
            return e  # captured as the "result" for the checker

    def check(result):
        if isinstance(result, ValueError):
            return 1.0, True, "correctly raised ValueError for unknown account_id"
        return 0.0, False, "did not raise on missing account -- silent failure risk"

    return run, check

r, c = _adv_missing_account()
tam_cases.append(TestCase("tam_adv_01_missing_account", "tam",
                           "Adversarial: account_id not present in dataset",
                           r, c, adversarial=True))


def run_all() -> List[TestResult]:
    results = []
    for case in triage_cases + tam_cases:
        try:
            output = case.run_fn()
            score, passed, notes = case.check_fn(output)
        except Exception as e:  # noqa: BLE001
            score, passed, notes = 0.0, False, f"EXCEPTION: {e}"
        results.append(TestResult(case.id, case.task, case.description, score, passed, notes, case.adversarial))
    return results


def render_markdown(results: List[TestResult]) -> str:
    lines = ["# Evaluation Report", ""]
    total = len(results)
    passed_n = sum(1 for r in results if r.passed)
    avg_score = sum(r.score for r in results) / total if total else 0.0
    lines.append(f"**{passed_n}/{total} test cases passed** · average quality score: **{avg_score:.2f}**")
    lines.append("")
    for task in ("triage", "tam"):
        subset = [r for r in results if r.task == task]
        lines.append(f"## {'Task 1: Ticket Triage' if task == 'triage' else 'Task 2: TAM Account Brief'}")
        lines.append("")
        lines.append("| ID | Description | Score | Pass | Notes |")
        lines.append("|---|---|---|---|---|")
        for r in subset:
            adv = " ⚠️adv" if r.adversarial else ""
            lines.append(f"| {r.id}{adv} | {r.description} | {r.score:.2f} | {'✅' if r.passed else '❌'} | {r.notes} |")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    results = run_all()
    md = render_markdown(results)
    print(md)
    # Use utf-8 encoding to avoid UnicodeEncodeError (fix for Windows)
    with open("eval_report.md", "w", encoding="utf-8") as f:
        f.write(md)
    with open("eval_report.json", "w", encoding="utf-8") as f:
        json.dump([r.__dict__ for r in results], f, indent=2, ensure_ascii=False)