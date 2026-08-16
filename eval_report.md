# Evaluation Report

**12/12 test cases passed** · average quality score: **1.00**

## Task 1: Ticket Triage

| ID | Description | Score | Pass | Notes |
|---|---|---|---|---|
| triage_01_p1_outage | Clear P1 auth outage | 1.00 | ✅ | all fields matched |
| triage_02_p2_integration | P2 intermittent rate limiting | 1.00 | ✅ | all fields matched |
| triage_03_p4_feature_request | Low-urgency feature request | 1.00 | ✅ | all fields matched |
| triage_04_p3_billing | Standard billing question | 1.00 | ✅ | all fields matched |
| triage_05_security_offboarding | Security-flagged session issue | 1.00 | ✅ | all fields matched |
| triage_adv_01_ambiguous ⚠️adv | Adversarial: near-empty, ambiguous ticket with no clear category/urgency signal | 1.00 | ✅ | all fields matched |

## Task 2: TAM Account Brief

| ID | Description | Score | Pass | Notes |
|---|---|---|---|---|
| tam_01_at_risk | At-risk account with many tickets | 1.00 | ✅ | brief meets structural + grounding rubric |
| tam_02_healthy | Healthy account with increasing trend | 1.00 | ✅ | brief meets structural + grounding rubric |
| tam_03_new | New account with increasing trend | 1.00 | ✅ | brief meets structural + grounding rubric |
| tam_04_healthy_inactive | Healthy but inactive usage | 1.00 | ✅ | brief meets structural + grounding rubric |
| tam_05_healthy_increasing | Healthy with increasing trend | 1.00 | ✅ | brief meets structural + grounding rubric |
| tam_adv_01_missing_account ⚠️adv | Adversarial: account_id not present in dataset | 1.00 | ✅ | correctly raised ValueError for unknown account_id |
