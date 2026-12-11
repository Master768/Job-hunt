FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

# Install TeX Live (pdflatex + standard resume packages)
RUN apt-get update && apt-get install -y --no-install-recommends \
    texlive-latex-base \
    texlive-fonts-recommended \
    texlive-latex-extra \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml ./
COPY config ./config
COPY templates ./templates
COPY src ./src

RUN pip install --no-cache-dir .

EXPOSE 8080

# Secrets (OPENAI_API_KEY, etc.) are injected at runtime via env vars, never baked into the image.
CMD ["uvicorn", "jobpilot.api:app", "--host", "0.0.0.0", "--port", "8080"]
