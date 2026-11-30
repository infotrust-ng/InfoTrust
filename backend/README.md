# Electoral information backend

Python 3.11+ FastAPI modular monolith. See `../Docs/BACKEND.md` for domain and API contracts.


## Local setup

```bash
cp .env.example .env
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
docker compose up -d postgres redis minio
alembic upgrade head
uvicorn app.main:app --reload
```

The sample `.env` is for local development only. Replace its secrets before sharing an environment. The API is at `http://localhost:8000`, with OpenAPI at `/docs` and Prometheus metrics at `/metrics`. Liveness checks the process; readiness checks PostgreSQL.

Development authentication is opt-in through `ENABLE_DEV_AUTH=true` and cannot be used when `APP_ENV=production`. `POST /api/v1/auth/dev-token` issues an hour-long public-user token; reviewer and admin tokens must come from a configured JWT issuer. For real auth, set `JWT_JWKS_URL`, `JWT_ISSUER`, and `JWT_AUDIENCE`, then disable development auth.

Run `pytest` for local tests. Worker processes use the same image with Celery queues `default`, `crawl`, `media`, and `notifications`; `docker compose up --build` starts the API, workers and scheduler. Source, submission, assessment, review, feed and notification routers are mounted when their modules are present.
