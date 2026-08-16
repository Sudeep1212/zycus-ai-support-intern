"""Bonus: thin Streamlit UI for non-technical TAM/support users.

Run:  streamlit run streamlit_app.py
"""
import json

import streamlit as st

from app.kb import KBRetriever
from app.schemas import TicketInput
from app.tam_summarizer import summarize_account
from app.triage_agent import triage_ticket

st.set_page_config(page_title="Zycus AI Support & TAM Tooling", layout="wide")
st.title("🛠️ AI Support & TAM Tooling")

tab1, tab2 = st.tabs(["🎫 Ticket Triage", "📊 TAM Account Brief"])

with tab1:
    st.subheader("Triage an incoming ticket")
    subject = st.text_input("Subject", "SSO login loop after IdP metadata rotation")
    body = st.text_area(
        "Body", "Since we rotated our SAML IdP certificate this morning, users are "
        "stuck in a redirect loop. This is blocking our entire EMEA team.",
        height=140,
    )
    product = st.selectbox("Product", ["CloudSync", "DataBridge Pro", "SecureVault",
                                        "WorkflowEngine", "AnalyticsHub"])
    if st.button("Run Triage", type="primary"):
        retriever = KBRetriever()
        result = triage_ticket(TicketInput(subject=subject, body=body, product=product), retriever)
        c1, c2, c3 = st.columns(3)
        c1.metric("Urgency", result.urgency_tier.value)
        c2.metric("Category", result.issue_category)
        c3.metric("Team", result.recommended_team)
        st.info(result.urgency_reasoning)
        if result.pii_detected:
            st.warning("PII detected and redacted before processing.")
        st.markdown("**Draft first response:**")
        st.code(result.draft_first_response, language=None)
        if result.kb_matches:
            st.markdown("**Matched knowledge-base sections:**")
            for m in result.kb_matches:
                st.write(f"- `{m.doc_title}` → {m.matched_section} (score {m.relevance_score})")
        with st.expander("Raw JSON"):
            st.json(result.model_dump())

with tab2:
    st.subheader("Generate a TAM account brief")
    account_id = st.text_input("Account ID", "ACC-001")
    if st.button("Generate Brief", type="primary"):
        try:
            brief = summarize_account(account_id)
            st.metric("Health Score", f"{brief.health_score}/100")
            st.markdown("**Executive Summary**")
            st.write(brief.executive_summary)
            st.markdown("**Open Risks**")
            for risk in brief.open_risks or ["None flagged"]:
                st.write(f"- {risk}")
            st.markdown("**Churn / Escalation Flags**")
            for flag in brief.churn_flags:
                st.write(f"- **{flag.ticket_id}**: {flag.reason} — \"{flag.quote}\"")
            st.markdown("**Recommended Talking Points**")
            for tp in brief.recommended_talking_points:
                st.write(f"- {tp}")
            with st.expander("Raw JSON"):
                st.json(brief.model_dump())
        except ValueError as e:
            st.error(str(e))
