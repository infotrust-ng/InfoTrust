FROM python:3.12-slim
WORKDIR /srv

# ffprobe verifies uploaded audio/video duration and container metadata.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Copy and install shared blockchain integrity package
COPY blockchain /srv/blockchain
RUN pip install --no-cache-dir '/srv/blockchain[chain]'

# Copy and install backend application
COPY backend/pyproject.toml ./
COPY backend/app ./app
COPY backend/crawler ./crawler
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
# Read-only diagnostics (no secrets, no writes): scripts/qa_retrieval_diagnose.py
COPY backend/scripts ./scripts
RUN pip install --no-cache-dir .

EXPOSE 8000
# Free Render services can opt in to migrations during startup.
# Listen on the platform-assigned $PORT (Railway, Render); default 8000 for Compose and local runs.
CMD ["/bin/sh", "-c", "if [ \"${RUN_DB_MIGRATIONS:-false}\" = true ]; then alembic upgrade head || exit 1; fi; exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
