"""A minimal mimic of the Genesys Cloud Platform API.

Implements just enough of the OAuth + Conversations/Routing endpoints for the
voice agent to open support cases end-to-end without a real Genesys org.

Run:  uvicorn mock.genesys_mock:app --host 127.0.0.1 --port 8081
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Genesys Cloud Mock")

# In-memory stores (inspectable by the E2E test)
CASES: dict[str, dict] = {}
VALID_TOKEN = "mock-access-token"


@app.post("/oauth/token")
async def token(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("basic "):
        raise HTTPException(status_code=401, detail="missing basic credentials")
    return {"access_token": VALID_TOKEN, "token_type": "bearer", "expires_in": 3600}


def _auth(authorization: str | None) -> None:
    if authorization != f"Bearer {VALID_TOKEN}":
        raise HTTPException(status_code=401, detail="invalid token")


class CallbackData(BaseModel):
    summary: str | None = None
    priority: str | None = "medium"
    language: str | None = "en"
    source: str | None = None


class CallbackRequest(BaseModel):
    queueId: str
    callbackUserName: str
    callbackNumbers: list[str] = []
    data: CallbackData = CallbackData()


@app.post("/api/v2/conversations/callbacks")
async def create_callback(
    body: CallbackRequest, authorization: str | None = Header(default=None)
) -> dict:
    _auth(authorization)
    case_id = str(uuid.uuid4())
    record = {
        "id": case_id,
        "conversation": {"id": case_id},
        "status": "scheduled",
        "queueId": body.queueId,
        "callbackUserName": body.callbackUserName,
        "callbackNumbers": body.callbackNumbers,
        "data": body.data.model_dump(),
        "created": datetime.now(timezone.utc).isoformat(),
    }
    CASES[case_id] = record
    return record


@app.get("/api/v2/routing/queues/{queue_id}")
async def get_queue(queue_id: str, authorization: str | None = Header(default=None)) -> dict:
    _auth(authorization)
    return {"id": queue_id, "name": "Support Queue", "memberCount": 8}


# --- helpers for the automated E2E test ---
@app.get("/api/v2/mock/cases")
async def list_cases() -> dict:
    return {"total": len(CASES), "cases": list(CASES.values())}
