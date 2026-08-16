"""
generate_mock_data.py
----------------------
Deterministic synthetic data generator standing in for the starter repo's
data/tickets.json and data/accounts.json until the real files are dropped in.

Usage:
    python scripts/generate_mock_data.py

This is NOT part of the production pipeline -- it only seeds local dev data.
Replace data/tickets.json and data/accounts.json with the real starter-repo
files before final submission; nothing downstream needs to change.
"""
import json
import random
from datetime import datetime, timedelta

random.seed(42)

PRODUCTS = ["CloudSync", "DataBridge Pro", "SecureVault", "WorkflowEngine", "AnalyticsHub"]

CATEGORIES = ["Authentication/SSO", "Performance", "Integration", "Billing",
              "Onboarding", "Bug Report", "Feature Request", "Data Sync"]

TICKET_TEMPLATES = [
    ("SSO login loop after IdP metadata rotation",
     "Since we rotated our SAML IdP certificate this morning, users are stuck in a "
     "redirect loop between {product} and our identity provider. Approximately 40 "
     "users affected. This is blocking our entire EMEA team from working."),
    ("Nightly sync job silently failing",
     "The scheduled sync between {product} and our warehouse has not completed "
     "successfully for the last 3 nights. No error surfaces in the UI, but the "
     "row counts in our downstream tables are stale. Logs attached separately."),
    ("Dashboard widgets loading slowly (8-12s)",
     "{product} dashboards that used to load in under 2 seconds are now taking "
     "8-12 seconds consistently since last week's release. We have a QBR with our "
     "own customers tomorrow and this is very visible."),
    ("Unexpected overage charge on invoice",
     "Our latest invoice shows an overage line item we don't understand -- we did "
     "not increase seats or usage this cycle as far as we can tell. Can someone "
     "clarify the calculation before we escalate internally?"),
    ("API integration returning 429s intermittently",
     "Our integration hitting the {product} REST API is getting sporadic 429 "
     "responses even though we are well under the documented rate limit. Started "
     "roughly 2 days ago, no code changes on our end."),
    ("New workspace setup - onboarding checklist unclear",
     "We just provisioned a new workspace for our APAC subsidiary and the "
     "onboarding checklist references steps that don't match what we see in the "
     "admin console. Would love a quick walkthrough."),
    ("Feature request: bulk export to Parquet",
     "Several of our analysts have asked whether {product} can export result sets "
     "directly to Parquet instead of CSV -- would save us a daily conversion step. "
     "Not urgent, just want to register interest."),
    ("Data mismatch between source system and {product}",
     "We're seeing row-count discrepancies of roughly 1-2% between our source "
     "database and what shows up in {product} after sync. Not sure yet if this is "
     "a timing issue or a real data loss."),
    ("Cannot revoke access for offboarded employee",
     "We offboarded an employee last week and removed them from our IdP group, but "
     "they still appear to have an active session in {product}. This is a security "
     "concern for us and needs prompt attention.",),
    ("Question about SSO + SCIM provisioning support",
     "Are we able to combine SAML SSO with SCIM-based user provisioning on our "
     "current plan, or is that only available on the enterprise tier? Just doing "
     "some planning ahead of a renewal conversation."),
    ("Total outage - cannot log in at all",
     "As of 10 minutes ago nobody at our company can log into {product} -- the "
     "login page itself is timing out. This is a full outage for us and every "
     "team is blocked. Please treat as highest priority."),
    ("Minor UI text cutoff on settings page",
     "On the account settings page, the 'Notification Preferences' label is "
     "slightly cut off on smaller screens. Cosmetic only, no functional impact.")
]

URGENCY_HINTS = {
    "P1": ["outage", "cannot log in", "blocking our entire", "security concern",
           "highest priority", "full outage"],
    "P2": ["8-12 seconds", "429", "silently failing", "row-count discrepancies"],
}

CUSTOMER_NAMES = [
    "Northwind Traders", "Contoso Global", "Fabrikam Industries", "Initech Corp",
    "Globex Corporation", "Umbrella Analytics", "Wonka Data Systems", "Stark Cloud",
    "Wayne Enterprises Digital", "Hooli Platforms", "Soylent Systems", "Aperture Labs",
    "Pied Piper Networks", "Massive Dynamic", "Cyberdyne Solutions", "Tyrell Data Corp"
]

CSM_NOTES = [
    "Renewal in 45 days, health trending down after two P1s this quarter.",
    "Champion recently left the company; re-establishing relationship with new admin.",
    "Expansion opportunity flagged -- evaluating AnalyticsHub add-on.",
    "Consistently high CSAT, strong advocate, potential case-study candidate.",
    "Usage has plateaued for two consecutive months.",
    "New workspace onboarded this quarter, still ramping.",
]


def gen_tickets(n=500):
    tickets = []
    base_date = datetime(2026, 5, 1)
    for i in range(1, n + 1):
        subj_t, body_t = random.choice(TICKET_TEMPLATES)
        product = random.choice(PRODUCTS)
        subject = subj_t.format(product=product)
        body = body_t.format(product=product)
        account_id = f"ACC-{random.randint(1, 50):03d}"
        created = base_date + timedelta(days=random.randint(0, 105),
                                         hours=random.randint(0, 23))
        # occasionally inject PII to exercise redaction paths
        if random.random() < 0.12:
            body += (f" You can reach me directly at "
                     f"user{i}@{random.choice(CUSTOMER_NAMES).split()[0].lower()}.com "
                     f"or call +1-415-555-{1000+i%9000:04d} if that's faster.")
        tickets.append({
            "ticket_id": f"TKT-{i:04d}",
            "account_id": account_id,
            "subject": subject,
            "body": body,
            "product": product,
            "created_at": created.isoformat() + "Z",
            "channel": random.choice(["email", "chat", "portal"]),
        })
    return tickets


def gen_accounts(n=50):
    accounts = []
    for i in range(1, n + 1):
        name = CUSTOMER_NAMES[(i - 1) % len(CUSTOMER_NAMES)] + (f" ({i})" if i > len(CUSTOMER_NAMES) else "")
        accounts.append({
            "account_id": f"ACC-{i:03d}",
            "account_name": name,
            "plan_tier": random.choice(["Starter", "Growth", "Enterprise"]),
            "arr_usd": random.choice([24000, 60000, 120000, 250000, 480000]),
            "renewal_date": (datetime(2026, 8, 16) + timedelta(days=random.randint(10, 300))).date().isoformat(),
            "csat_last_survey": round(random.uniform(2.5, 5.0), 1),
            "csm_notes": random.choice(CSM_NOTES),
            "primary_products": random.sample(PRODUCTS, k=random.randint(1, 3)),
        })
    return accounts


if __name__ == "__main__":
    import os
    out_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "tickets.json"), "w") as f:
        json.dump(gen_tickets(500), f, indent=2)
    with open(os.path.join(out_dir, "accounts.json"), "w") as f:
        json.dump(gen_accounts(50), f, indent=2)
    print("Wrote data/tickets.json (500) and data/accounts.json (50)")
