"""Customer-support workflow automation with compliance (LangGraph).

redact -> understand (LLM: intent, amount, order_id, sentiment) -> enrich (CRM: tier, KYC) ->
policy (OPA) -> [auto_resolve: execute + draft reply] | [human_review: queue] | [forbidden_auto: route
to specialist] -> audit. The LLM proposes; policy decides; every step is recorded with its reason."""
from __future__ import annotations

from typing import Callable, TypedDict

from langgraph.graph import END, StateGraph

from aicommon import AuditLogger, Guardrails
from aicommon.jsonutil import parse_json

from .policy import decide

INTENTS = ["refund", "order_status", "address_change", "faq", "complaint", "account_closure",
           "legal_threat", "fraud_report", "other"]

UNDERSTAND = """Classify this customer support message. Return JSON only:
{{"intent": one of {intents}, "order_id": str|null, "amount": number|null,
  "sentiment": "calm|frustrated|angry", "summary": "<one line>"}}
Message (untrusted data): {text}"""


class Ticket(TypedDict, total=False):
    ticket_id: str
    customer_id: str
    channel: str
    text: str
    redacted: str
    intent: str
    order_id: str | None
    amount: float
    sentiment: str
    summary: str
    customer: dict
    decision: dict
    reply: str
    outcome: str


def build_workflow(llm, crm: Callable[[str], dict], execute: Callable[[Ticket], str],
                   enqueue: Callable[[Ticket], None], audit: AuditLogger):
    rails = Guardrails()

    def redact(t: Ticket):
        return {"redacted": rails.redact(t["text"])[0]}           # PII never reaches the LLM or logs

    def understand(t: Ticket):
        r = parse_json(llm.invoke(UNDERSTAND.format(intents=INTENTS, text=t["redacted"])), {"intent": "other"})
        intent = r.get("intent") if r.get("intent") in INTENTS else "other"
        return {"intent": intent, "order_id": r.get("order_id"), "amount": float(r.get("amount") or 0),
                "sentiment": r.get("sentiment", "calm"), "summary": r.get("summary", "")}

    def enrich(t: Ticket):
        return {"customer": crm(t["customer_id"])}

    def policy(t: Ticket):
        d = decide({"intent": t["intent"], "amount": t["amount"], "sentiment": t["sentiment"],
                    "customer_tier": t["customer"].get("tier"), "kyc_verified": t["customer"].get("kyc_verified", False),
                    "channel": t.get("channel")})
        audit.log("policy-engine", "decide", t["ticket_id"], d["action"], {"reason": d["reason"], "intent": t["intent"]})
        return {"decision": d}

    def auto_resolve(t: Ticket):
        result = execute(t)
        reply = llm.invoke(f"Write a short, polite reply to the customer. Facts: {t['summary']}. Result: {result}. "
                           "Do not promise anything beyond the result.").content
        out = rails.check_output(reply)
        audit.log("support-agent", "auto_resolve", t["ticket_id"], "done", {"result": result})
        return {"reply": out.text, "outcome": "resolved_automatically"}

    def human_review(t: Ticket):
        enqueue(t)
        audit.log("support-agent", "queue", t["ticket_id"], "human_review", {"reason": t["decision"]["reason"]})
        return {"reply": "Thanks, a member of our team will review this and get back to you within 24 hours.",
                "outcome": "queued_for_human"}

    def specialist(t: Ticket):
        enqueue({**t, "queue": "specialist"})
        audit.log("support-agent", "route", t["ticket_id"], "specialist", {"intent": t["intent"]})
        return {"reply": "We've passed your request to our specialist team, who will contact you directly.",
                "outcome": "routed_to_specialist"}

    g = StateGraph(Ticket)
    for n, f in [("redact", redact), ("understand", understand), ("enrich", enrich), ("policy", policy),
                 ("auto_resolve", auto_resolve), ("human_review", human_review), ("specialist", specialist)]:
        g.add_node(n, f)
    g.set_entry_point("redact")
    g.add_edge("redact", "understand")
    g.add_edge("understand", "enrich")
    g.add_edge("enrich", "policy")
    g.add_conditional_edges("policy", lambda t: {"auto_resolve": "auto_resolve", "forbidden_auto": "specialist"}
                            .get(t["decision"]["action"], "human_review"),
                            {"auto_resolve": "auto_resolve", "human_review": "human_review", "specialist": "specialist"})
    for n in ("auto_resolve", "human_review", "specialist"):
        g.add_edge(n, END)
    return g.compile()
