"""FastAPI entry point.

Run with:  uvicorn app.main:app --reload
Docs at:   http://127.0.0.1:8000/docs
"""
import asyncio
import json

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.kb import KBRetriever
from app.schemas import AccountBrief, TicketInput, TriageResult
from app.tam_summarizer import summarize_account
from app.triage_agent import triage_ticket

app = FastAPI(
    title="Zycus AI Support & TAM Tooling",
    description="Ticket triage agent + TAM account health summariser (take-home submission).",
    version="1.0.0",
)

# ─── CORS ────────────────────────────────────────────────────────────────
# Allow the HTML/JS UI (served from localhost:8001) to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # For development; restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_retriever = KBRetriever()  # loaded once at startup, reused across requests


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/triage", response_model=TriageResult)
def triage(ticket: TicketInput):
    """Task 1: classify + route + draft first response for a raw ticket."""
    return triage_ticket(ticket, retriever=_retriever)


@app.get("/accounts/{account_id}/brief", response_model=AccountBrief)
def account_brief(account_id: str):
    """Task 2: generate a deterministic TAM account health brief."""
    try:
        return summarize_account(account_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/triage/stream")
async def triage_stream(ticket: TicketInput):
    """Bonus: streaming variant -- yields the triage result field-by-field.

    Demonstrates the streaming pattern requested in the bonus section. A real
    token-level LLM stream would proxy provider SSE chunks here; since the
    default deterministic path has no token stream to proxy, we stream the
    structured result incrementally instead, which is the meaningful UX unit
    for this endpoint (an agent reading a growing JSON object).
    """
    result = triage_ticket(ticket, retriever=_retriever)

    async def gen():
        payload = result.model_dump()
        for key, value in payload.items():
            yield json.dumps({key: value}) + "\n"
            await asyncio.sleep(0.05)

    return StreamingResponse(gen(), media_type="application/x-ndjson")