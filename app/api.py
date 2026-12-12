"""Support automation API (2+ replicas on GKE, so queue state lives in Postgres/Cloud SQL)."""
from __future__ import annotations

import os
import uuid
from functools import lru_cache

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import JSON, Column, MetaData, String, Table, create_engine, insert, select, update

from aicommon import AuditLogger, get_chat_model, get_settings

from .workflow import build_workflow

app = FastAPI(title="Support Workflow Automation")
md = MetaData()
queue = Table("review_queue", md, Column("ticket_id", String, primary_key=True), Column("queue", String),
              Column("status", String), Column("ticket", JSON), Column("resolution", JSON))
engine = create_engine(os.getenv("DATABASE_URL", "sqlite:////tmp/support.db"), future=True)
md.create_all(engine)

# Demo CRM; replace with the client's CRM adapter (see p07/app/crm.py for the pattern)
CRM = {"C1": {"tier": "gold", "kyc_verified": True}, "C2": {"tier": "basic", "kyc_verified": False}}


def crm_lookup(cid: str) -> dict:
    return CRM.get(cid, {"tier": "basic", "kyc_verified": False})


def execute(t) -> str:
    if t["intent"] == "refund":
        return f"Refund of INR {t['amount']:.0f} for order {t.get('order_id')} initiated (ref RF-{uuid.uuid4().hex[:6]})"
    if t["intent"] == "address_change":
        return "Delivery address updated"
    return "Information shared"


def enqueue(t) -> None:
    with engine.begin() as c:
        c.execute(insert(queue).values(ticket_id=t["ticket_id"], queue=t.get("queue", "review"), status="pending",
                                       ticket={k: v for k, v in t.items() if k != "text"}))   # raw text not stored


@lru_cache
def audit():
    return AuditLogger(get_settings().audit_log_path)


@lru_cache
def wf():
    return build_workflow(get_chat_model(), crm_lookup, execute, enqueue, audit())


class Incoming(BaseModel):
    customer_id: str
    channel: str = "chat"
    text: str = Field(min_length=2, max_length=5000)


class Resolution(BaseModel):
    approve: bool
    note: str = Field(min_length=3)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/tickets")
def new_ticket(m: Incoming):
    tid = "T-" + uuid.uuid4().hex[:8]
    out = wf().invoke({"ticket_id": tid, **m.model_dump()})
    return {"ticket_id": tid, "intent": out["intent"], "decision": out["decision"], "outcome": out["outcome"],
            "reply": out["reply"]}


@app.get("/queue")
def list_queue(status: str = "pending"):
    with engine.begin() as c:
        return [dict(r) for r in c.execute(select(queue).where(queue.c.status == status)).mappings()]


@app.post("/queue/{tid}/resolve")
def resolve(tid: str, r: Resolution, x_agent_id: str = Header(...)):
    with engine.begin() as c:
        row = c.execute(select(queue).where(queue.c.ticket_id == tid)).mappings().first()
        if not row or row["status"] != "pending":
            raise HTTPException(404, "not pending")
        result = execute(row["ticket"]) if r.approve else "declined"
        c.execute(update(queue).where(queue.c.ticket_id == tid).values(
            status="approved" if r.approve else "declined", resolution={"by": x_agent_id, "note": r.note, "result": result}))
    audit().log(x_agent_id, "human_decision", tid, "approved" if r.approve else "declined", {"note": r.note})
    return {"ticket_id": tid, "result": result}
