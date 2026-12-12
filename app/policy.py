"""Policy decision point. In GKE an OPA sidecar evaluates policy/support.rego (OPA_URL set);
locally the same rules run in Python so tests and laptops need no OPA."""
from __future__ import annotations

import os

import httpx

FORBIDDEN = {"account_closure", "legal_threat", "fraud_report"}
REFUND_AUTO_LIMIT = 2000


def _local(i: dict) -> dict:
    intent = i.get("intent")
    if intent in FORBIDDEN:
        return {"action": "forbidden_auto", "reason": f"intent {intent} always goes to a specialist"}
    if intent == "refund":
        if i.get("amount", 0) > REFUND_AUTO_LIMIT:
            return {"action": "human_review", "reason": "refund above auto-approval limit"}
        if i.get("kyc_verified") and i.get("sentiment") != "angry":
            return {"action": "auto_resolve", "reason": "low-value refund within policy"}
    if intent in {"order_status", "faq"}:
        return {"action": "auto_resolve", "reason": "informational request"}
    if intent == "address_change":
        return ({"action": "auto_resolve", "reason": "verified address change"} if i.get("kyc_verified")
                else {"action": "human_review", "reason": "address change needs KYC"})
    return {"action": "human_review", "reason": "no rule matched"}


def decide(policy_input: dict) -> dict:
    url = os.getenv("OPA_URL")          # e.g. http://localhost:8181 (sidecar)
    if not url:
        return _local(policy_input)
    r = httpx.post(f"{url}/v1/data/support/automation/decision", json={"input": policy_input}, timeout=3)
    r.raise_for_status()
    return r.json().get("result") or {"action": "human_review", "reason": "OPA returned no result"}
