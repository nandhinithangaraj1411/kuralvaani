"""KuralVaani: FastAPI app serving the voice UI and a stateless conversation API."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import intent
from .state_machine import GRIEVANCES, SMS_OUTBOX, converse

STATIC = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="KuralVaani", version="1.0.0")


class ConverseIn(BaseModel):
    # start | restart | hub | start_intent | utterance | noinput | set_lang | report
    event: str = "utterance"
    state: dict | None = None          # the client-held conversation state
    text: str | None = None            # best transcript
    alternatives: list[str] = Field(default_factory=list)
    confidence: float | None = None
    lang: str | None = None            # for start, hub, start_intent, set_lang, report
    # for start_intent: open this feature directly, no voice classification
    intent: Literal["pension", "eligibility", "file_complaint", "track_status"] | None = None
    prefer: str | None = None          # browser language hint for the first listen


@app.post("/api/converse")
def api_converse(body: ConverseIn):
    return converse(body.event, body.state, body.text, body.alternatives[:5],
                    body.confidence, body.lang, body.prefer, body.intent)


@app.get("/api/config")
def api_config():
    return {"llm": intent.llm_status()}


@app.get("/api/grievances")
def api_grievances():
    """Mock store of filed grievances / applications (in memory, resets on restart)."""
    return {"count": len(GRIEVANCES), "items": GRIEVANCES}


@app.get("/api/sms")
def api_sms():
    """Mock SMS outbox: addresses "sent to your phone" (in memory, resets on restart)."""
    return {"count": len(SMS_OUTBOX), "items": SMS_OUTBOX}


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
