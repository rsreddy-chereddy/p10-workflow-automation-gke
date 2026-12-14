# P10 · Business Workflow Automation with Compliance (customer support agent) on GKE

> A customer-support workflow agent where an OPA policy, not the LLM, decides what can be done automatically. Runs on GKE Autopilot with Cloud SQL and Workload Identity.

![Python](https://img.shields.io/badge/python-3.11-blue)
![Tests](https://img.shields.io/badge/tests-offline%20%E2%9C%93-brightgreen)
![Status](https://img.shields.io/badge/status-portfolio%20project-informational)

## Overview

Support teams want to automate routine tickets such as small refunds without losing control. Each ticket is PII-redacted, the LLM extracts intent, amount and sentiment, and the case is enriched from the CRM. An Open Policy Agent policy then decides whether to auto-resolve, send it for human review or restrict it to a specialist. Every decision and its reason goes into a hash-chained audit log. On GKE Autopilot the service scales from 2 to 6 replicas, with OPA and the Cloud SQL Auth Proxy as sidecars, Workload Identity instead of keys, a NetworkPolicy and a GCE Ingress.

## Architecture

```mermaid
flowchart LR
    T["Ticket"] --> PII["PII redaction"] --> LLM["LLM: intent, amount, sentiment"] --> CRM["CRM enrichment"] --> OPA{"OPA policy"}
    OPA -- auto-resolve --> EX["Execute + reply"]
    OPA -- review --> Q["Human queue"]
    OPA -- specialist --> SQ["Specialist queue"]
    EX & Q & SQ --> AU["Hash-chained audit"]
    subgraph GKE["GKE Autopilot pod"]
      APP["App"] --- OPS["OPA sidecar"] --- SQLP["Cloud SQL proxy"]
    end
```

## Highlights

- Policy-as-code with Rego, including unit tests run by `opa test`
- PII redaction before any LLM call and a hash-chained audit trail of every decision
- Human-in-the-loop queue with approve/reject endpoints
- GKE Autopilot: HPA 2–6 replicas, OPA sidecar, Cloud SQL Auth Proxy, Workload Identity, NetworkPolicy, Ingress
- Deploy and cleanup scripts for the whole GCP footprint

## Tech stack

| Area | Tools |
|---|---|
| Workflow | LangGraph, Vertex AI Gemini / OpenAI |
| Policy | Open Policy Agent (Rego) |
| Data | Cloud SQL Postgres, SQLite locally |
| Serving | FastAPI |
| Platform | GKE Autopilot, Workload Identity, Artifact Registry |

## Repository layout

| Path | Purpose |
|---|---|
| `app/workflow.py` | Ticket workflow: redact → understand → enrich → decide → act |
| `app/policy.py` | OPA client with a local Python fallback |
| `app/api.py` | Tickets and review-queue API |
| `policy/` | Rego policy and its tests |
| `k8s/app.yaml` | Deployment, HPA, sidecars, NetworkPolicy, Ingress |
| `deploy/` | GKE deploy and cleanup |
| `libs/aicommon/` | Shared library (see below) |
| `tests/` | Offline tests |

## Quick start

Requires Python 3.11+ and the Databricks CLI.

```bash
pip install -e libs/aicommon[all] && pip install -r requirements.txt
uvicorn app.api:app --port 8080            # local: Python copy of the policy, SQLite queue
curl -X POST localhost:8080/tickets -H 'Content-Type: application/json' \
  -d '{"customer_id":"C1","text":"Please refund INR 499 for order O123, the item was damaged"}'
curl localhost:8080/queue
curl -X POST localhost:8080/queue/T-xxxx/resolve -H 'X-Agent-Id: raja' -H 'Content-Type: application/json' \
  -d '{"approve":true,"note":"verified damage photos"}'
opa test policy/ -v                        # policy unit tests
PYTHONPATH=. pytest -q tests
PROJECT_ID=... DB_PASS=... bash deploy/deploy_gke.sh
PROJECT_ID=... bash deploy/cleanup_gke.sh
```

## Tests

The test suite runs fully offline with fake LLMs and in-memory stores, so no API keys or cloud resources are needed.

```bash
make install && make test
opa test policy/ -v        # policy unit tests (needs the OPA CLI)
```

## Shared library

`libs/aicommon/` is a small shared package used across the series: typed settings, an LLM factory (`LLM_PROVIDER` = `openai`, `vertex`, `databricks` or `litellm`), guardrails, a hash-chained audit log, chunking helpers and Qdrant utilities.

## About

Part of a 13-project series of end-to-end GenAI systems built by [@rsreddy-chereddy](https://github.com/rsreddy-chereddy), following Krish Naik Academy course outlines. All sample data is synthetic.
