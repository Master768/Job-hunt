# Deployment Guide (Docker & Google Cloud Run)

## 1. Local Docker Build & Run

Build the image (includes Python 3.11 + `pdflatex` with zero secrets baked in):
```powershell
docker build -t jobpilot-api .
docker run --rm -p 8080:8080 -e OPENAI_API_KEY="$env:OPENAI_API_KEY" jobpilot-api
```

## 2. Google Cloud Run (Scale to Zero)

```bash
gcloud run deploy jobpilot-api \
  --source . \
  --region asia-south1 \
  --platform managed \
  --allow-unauthenticated \
  --min-instances 0 \
  --max-instances 2 \
  --memory 2Gi \
  --set-secrets="OPENAI_API_KEY=OPENAI_API_KEY:latest"
```

- `--min-instances 0` ensures **scale-to-zero** when idle (no compute charges when unused).
- Store API keys in **Google Cloud Secret Manager** and pass via `--set-secrets` (never in `Dockerfile` or `ENV` defaults).

## 3. Billing Budget Alert (Required Safety Guard)

In **Google Cloud Console -> Billing -> Budgets & alerts**:
1. Create a monthly budget (e.g., `$5` or `$10` USD) scoped to your JobPilot project.
2. Set email alert thresholds at **50%**, **90%**, and **100%**.
3. Set a corresponding spend cap on your LLM provider dashboard (OpenAI / Anthropic / OpenRouter).
