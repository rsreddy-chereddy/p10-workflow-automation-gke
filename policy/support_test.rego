# opa test policy/ -v
package support.automation_test

import rego.v1

import data.support.automation

test_small_refund_auto if {
	automation.decision.action == "auto_resolve" with input as {"intent": "refund", "amount": 500, "kyc_verified": true, "sentiment": "calm"}
}

test_big_refund_human if {
	automation.decision.action == "human_review" with input as {"intent": "refund", "amount": 9000, "kyc_verified": true, "sentiment": "calm"}
}

test_closure_forbidden if {
	automation.decision.action == "forbidden_auto" with input as {"intent": "account_closure"}
}
