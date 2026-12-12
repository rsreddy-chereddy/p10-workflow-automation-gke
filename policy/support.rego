# OPA policy: what the support agent may do on its own.
# input = {"intent", "amount", "customer_tier", "kyc_verified", "sentiment", "channel"}
package support.automation

import rego.v1

default decision := {"action": "human_review", "reason": "no rule matched"}

forbidden_intents := {"account_closure", "legal_threat", "fraud_report"}

decision := {"action": "forbidden_auto", "reason": sprintf("intent %s always goes to a specialist", [input.intent])} if {
	input.intent in forbidden_intents
}

decision := {"action": "auto_resolve", "reason": "low-value refund within policy"} if {
	input.intent == "refund"
	input.amount <= 2000
	input.kyc_verified
	input.sentiment != "angry"
}

decision := {"action": "human_review", "reason": "refund above auto-approval limit"} if {
	input.intent == "refund"
	input.amount > 2000
}

decision := {"action": "auto_resolve", "reason": "informational request"} if {
	input.intent in {"order_status", "faq"}
}

decision := {"action": "human_review", "reason": "address change needs KYC"} if {
	input.intent == "address_change"
	not input.kyc_verified
}

decision := {"action": "auto_resolve", "reason": "verified address change"} if {
	input.intent == "address_change"
	input.kyc_verified
}
