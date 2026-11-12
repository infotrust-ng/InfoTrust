# Repository guidance

- Read `Docs/BACKEND.md` and the owner decisions in `multi-agent-orchestrator/coordination.md` before backend work.
- Task ownership, branches and worktrees are managed by ORCHESTRATOR. Follow the live backlog and claims in `multi-agent-orchestrator/agentmeeting.md`; do not edit product files in the primary checkout.
- Backend code lives under `backend/app/`. Keep HTTP handlers thin, domain logic in services, and database models separate from API schemas.
- From `backend/`, install with `pip install -e '.[dev]'`, run tests with `pytest`, and validate the initial schema with `alembic upgrade head --sql`. Docker Compose services are defined in `backend/docker-compose.yml` but have not been exercised in this checkout.
- Store secrets in untracked `.env` files; use `.env.example` only as a template.
