# Nerdy voice sales agent — container for GCP Cloud Run (PRD stack: GCP + Docker).
#
# Why editable install: voice/server.py resolves the web/ UI by relative path
# (parents[2]/web). A plain wheel install relocates the package into
# site-packages and that relative path no longer finds web/, so the demo "/"
# 404s. `pip install -e .` keeps the package importable while leaving the source
# tree at /app/src, so parents[2] == /app and /app/web resolves. This also
# mirrors how the app runs locally (`pip install -e .`).
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependency layer first (changes less often than source → better build cache).
# README.md is required because pyproject.toml declares it as the project readme.
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN pip install -e .

# Runtime assets: the browser UI served at "/" (same-origin as the /voice WS).
COPY web/ ./web/

# Cloud Run injects $PORT (default 8080) and terminates HTTPS for us. Bind
# 0.0.0.0 so the container is reachable from the Cloud Run front end.
ENV PORT=8080
EXPOSE 8080
CMD ["sh", "-c", "uvicorn voice.server:app --host 0.0.0.0 --port ${PORT}"]
