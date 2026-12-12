#!/usr/bin/env bash
# GKE Autopilot + Cloud SQL (Postgres) + Workload Identity + OPA sidecar. Run from the repo root.
set -euo pipefail
PROJECT_ID=${PROJECT_ID:?}; REGION=${REGION:-us-central1}; CLUSTER=support-cluster
DB_PASS=${DB_PASS:?set a database password}
SQL=support-pg; GSA=support-agent@$PROJECT_ID.iam.gserviceaccount.com
IMAGE=$REGION-docker.pkg.dev/$PROJECT_ID/genai-projects/p10-support:$(git rev-parse --short HEAD 2>/dev/null || date +%s)

gcloud config set project "$PROJECT_ID"
gcloud services enable container.googleapis.com sqladmin.googleapis.com aiplatform.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com servicenetworking.googleapis.com

# Cluster (Autopilot has Workload Identity on by default)
gcloud container clusters describe $CLUSTER --region "$REGION" >/dev/null 2>&1 || \
  gcloud container clusters create-auto $CLUSTER --region "$REGION"
gcloud container clusters get-credentials $CLUSTER --region "$REGION"

# Cloud SQL with private IP on the default VPC
gcloud compute addresses describe google-managed-services-default --global >/dev/null 2>&1 || {
  gcloud compute addresses create google-managed-services-default --global --purpose=VPC_PEERING --prefix-length=16 --network=default
  gcloud services vpc-peerings connect --service=servicenetworking.googleapis.com --ranges=google-managed-services-default --network=default; }
gcloud sql instances describe $SQL >/dev/null 2>&1 || \
  gcloud sql instances create $SQL --database-version=POSTGRES_16 --tier=db-f1-micro --region "$REGION" \
    --network=default --no-assign-ip
gcloud sql databases create support --instance $SQL 2>/dev/null || true
gcloud sql users create support --instance $SQL --password "$DB_PASS" 2>/dev/null || true
SQL_INSTANCE=$(gcloud sql instances describe $SQL --format 'value(connectionName)')

# Google service account for the pods: Vertex AI + Cloud SQL client, bound to the KSA via Workload Identity
gcloud iam service-accounts describe "$GSA" >/dev/null 2>&1 || gcloud iam service-accounts create support-agent
for r in roles/aiplatform.user roles/cloudsql.client; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member "serviceAccount:$GSA" --role $r --quiet >/dev/null
done
gcloud iam service-accounts add-iam-policy-binding "$GSA" --role roles/iam.workloadIdentityUser \
  --member "serviceAccount:$PROJECT_ID.svc.id.goog[support/support-agent]" --quiet >/dev/null

# Image
gcloud artifacts repositories describe genai-projects --location "$REGION" >/dev/null 2>&1 || \
  gcloud artifacts repositories create genai-projects --repository-format=docker --location "$REGION"
gcloud builds submit . --config=- <<EOF
steps:
- name: gcr.io/cloud-builders/docker
  args: [build, -f, Dockerfile, -t, $IMAGE, .]
images: [$IMAGE]
EOF

# Kubernetes objects
export PROJECT_ID REGION IMAGE SQL_INSTANCE
envsubst < k8s/app.yaml | kubectl apply -f -
kubectl -n support create configmap opa-policy --from-file=policy/support.rego \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n support create secret generic support-db \
  --from-literal=url="postgresql+psycopg://support:$DB_PASS@localhost:5432/support" --dry-run=client -o yaml | kubectl apply -f -
kubectl -n support rollout restart deploy/support-agent
kubectl -n support rollout status deploy/support-agent
echo "Ingress IP (takes a few minutes): kubectl -n support get ingress support-agent"
