#!/usr/bin/env bash
set -euo pipefail
PROJECT_ID=${PROJECT_ID:?}; REGION=${REGION:-us-central1}
gcloud container clusters delete support-cluster --region "$REGION" --quiet || true
gcloud sql instances delete support-pg --quiet || true
gcloud iam service-accounts delete "support-agent@$PROJECT_ID.iam.gserviceaccount.com" --quiet || true
gcloud artifacts docker images delete "$REGION-docker.pkg.dev/$PROJECT_ID/genai-projects/p10-support" --delete-tags --quiet || true
