from langchain_core.language_models import FakeListChatModel

from aicommon import AuditLogger
from app.policy import _local
from app.workflow import build_workflow


def _run(llm_json, customer, tmp_path, reply="Done!"):
    queued, executed = [], []
    wf = build_workflow(FakeListChatModel(responses=[llm_json, reply]), lambda c: customer,
                        lambda t: executed.append(t["intent"]) or "ok", queued.append,
                        AuditLogger(str(tmp_path / "a.jsonl")))
    out = wf.invoke({"ticket_id": "T1", "customer_id": "C1", "channel": "chat",
                     "text": "Refund my order O1, email me at a@b.com"})
    return out, queued, executed


def test_small_refund_auto_resolved_and_pii_redacted(tmp_path):
    out, q, ex = _run('{"intent":"refund","order_id":"O1","amount":499,"sentiment":"calm","summary":"refund"}',
                      {"kyc_verified": True}, tmp_path)
    assert out["outcome"] == "resolved_automatically" and ex == ["refund"] and not q
    assert "a@b.com" not in out["redacted"]


def test_large_refund_goes_to_human(tmp_path):
    out, q, ex = _run('{"intent":"refund","amount":15000,"sentiment":"calm"}', {"kyc_verified": True}, tmp_path)
    assert out["outcome"] == "queued_for_human" and q and not ex


def test_account_closure_never_automated(tmp_path):
    out, q, ex = _run('{"intent":"account_closure","sentiment":"angry"}', {"kyc_verified": True}, tmp_path)
    assert out["outcome"] == "routed_to_specialist" and not ex


def test_policy_matches_rego_cases():
    assert _local({"intent": "address_change", "kyc_verified": False})["action"] == "human_review"
    assert _local({"intent": "refund", "amount": 100, "kyc_verified": True, "sentiment": "angry"})["action"] == "human_review"
