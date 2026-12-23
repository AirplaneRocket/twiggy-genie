#!/usr/bin/env bash
# Deploy the Twiggy backend to Cloud Run. Prereqs (once):
#   gcloud config set project <PROJECT_ID>
#   gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com cloudbuild.googleapis.com
#   printf '%s' "$DATABASE_URL"   | gcloud secrets create twiggy-database-url --data-file=-
#   printf '%s' "$GEMINI_API_KEY" | gcloud secrets create twiggy-gemini-key  --data-file=-
#   (grant the Cloud Run runtime service account roles/secretmanager.secretAccessor)
set -euo pipefail
REGION="${REGION:-asia-south1}"
SERVICE="${SERVICE:-twiggy-api}"
CORS_ORIGINS="${CORS_ORIGINS:-http://localhost:3000}"
cd "$(dirname "$0")/../backend"
gcloud run deploy "$SERVICE" \
  --source . \
  --region "$REGION" \
  --min-instances 1 --max-instances 1 \
  --no-cpu-throttling \
  --timeout 3600 \
  --memory 1Gi \
  --set-secrets "DATABASE_URL=twiggy-database-url:latest,GEMINI_API_KEY=twiggy-gemini-key:latest" \
  --set-env-vars "^@^CORS_ORIGINS=${CORS_ORIGINS}@PUBLIC_BASE_URL=${PUBLIC_BASE_URL:-}" \
  --allow-unauthenticated
URL="$(gcloud run services describe "$SERVICE" --region "$REGION" --format 'value(status.url)')"
echo "Deployed: $URL"
curl -fsS "$URL/healthz" && echo
