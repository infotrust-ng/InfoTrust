from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api.dependencies import get_db
from app.api.v1.health import expected_schema_head
from app.main import app


class DB:
    def execute(self, statement):
        assert str(statement) in {"SELECT 1", "SELECT version_num FROM alembic_version"}
        if "alembic_version" in str(statement):
            return SimpleNamespace(fetchone=lambda: (expected_schema_head() or "0003_temporal_evidence",))
        return None


def test_live_ready_and_metrics():
    app.dependency_overrides[get_db] = lambda: DB()
    try:
        with TestClient(app) as client:
            live = client.get("/api/v1/health/live", headers={"X-Request-ID": "test-123"})
            assert live.status_code == 200
            assert live.json() == {"data": {"status": "ok", "commit": "unknown"}, "request_id": "test-123"}
            assert live.headers["X-Request-ID"] == "test-123"
            assert client.get("/api/v1/health/ready").json()["data"]["status"] == "ready"
            assert "api_requests_total" in client.get("/metrics").text
    finally:
        app.dependency_overrides.clear()


def test_readiness_requires_migrated_schema():
    class UnmigratedDB:
        def execute(self, statement):
            if "alembic_version" in str(statement):
                raise RuntimeError("relation alembic_version does not exist")

    app.dependency_overrides[get_db] = lambda: UnmigratedDB()
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/health/ready")
            assert response.status_code == 503
            assert response.json()["error"]["message"] == "Database schema is not migrated"
    finally:
        app.dependency_overrides.clear()


def test_readiness_requires_the_expected_schema_revision():
    class OldRevisionDB:
        def execute(self, statement):
            if "alembic_version" in str(statement):
                return SimpleNamespace(fetchone=lambda: ("0001_initial",))
            return None

    app.dependency_overrides[get_db] = lambda: OldRevisionDB()
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/health/ready")
            assert response.status_code == 503
            assert "expected" in response.json()["error"]["message"]
    finally:
        app.dependency_overrides.clear()


def test_readiness_failure_uses_error_envelope():
    class BrokenDB:
        def execute(self, statement):
            raise RuntimeError("connection failed")

    app.dependency_overrides[get_db] = lambda: BrokenDB()
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/health/ready")
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    finally:
        app.dependency_overrides.clear()


def test_dev_auth_only_issues_public_user_token():
    with TestClient(app) as client:
        response = client.post("/api/v1/auth/dev-token", json={"subject": "test-user"})
        assert response.status_code == 200
        token = response.json()["data"]["access_token"]
        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.json()["data"] == {"subject": "test-user", "role": "public_user"}
        privileged = client.post("/api/v1/auth/dev-token", json={"subject": "test-user", "role": "admin"})
        assert privileged.status_code == 403


def test_cors_allows_custom_domain_and_project_vercel_previews():
    with TestClient(app) as client:
        for origin in ("https://infotrust.ng", "https://www.infotrust.ng",
                       "https://infotrust-preview.vercel.app",
                       "https://infotrust-git-feat-voice.vercel.app"):
            res = client.options(
                "/api/v1/health/live",
                headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
            )
            assert res.status_code == 200
            assert res.headers.get("access-control-allow-origin") == origin
        # Another project's preview must not receive an allow-origin header.
        foreign = client.options(
            "/api/v1/health/live",
            headers={"Origin": "https://evil-project.vercel.app", "Access-Control-Request-Method": "GET"},
        )
        assert foreign.headers.get("access-control-allow-origin") is None


def test_database_url_normalizes_paas_schemes():
    from app.core.config import Settings

    s1 = Settings(
        database_url="postgres://user:pass@host:5432/db",
        enable_dev_auth=True,
        jwt_dev_secret="secret",
    )
    s2 = Settings(
        database_url="postgresql://user:pass@host:5432/db",
        enable_dev_auth=True,
        jwt_dev_secret="secret",
    )
    assert s1.database_url == "postgresql+psycopg://user:pass@host:5432/db"
    assert s2.database_url == "postgresql+psycopg://user:pass@host:5432/db"


def test_live_reports_the_deployed_commit(monkeypatch):
    for name in ("RENDER_GIT_COMMIT", "RAILWAY_GIT_COMMIT_SHA", "GIT_COMMIT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RENDER_GIT_COMMIT", "50D5586ABCDEF0123456789ABCDEF0123456789A")
    with TestClient(app) as client:
        assert client.get("/api/v1/health/live").json()["data"]["commit"] == "50d5586abcdef0123456789abcdef0123456789a"


def test_live_never_echoes_a_malformed_commit_value(monkeypatch):
    for name in ("RENDER_GIT_COMMIT", "RAILWAY_GIT_COMMIT_SHA", "GIT_COMMIT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_COMMIT", "<script>secret-token</script>")
    with TestClient(app) as client:
        assert client.get("/api/v1/health/live").json()["data"]["commit"] == "unknown"


def _production_settings(**overrides):
    from app.core.config import Settings

    values = dict(
        app_env="production",
        expose_ops=False,
        enable_dev_auth=False,
        jwt_jwks_url="https://idp.example/.well-known/jwks.json",
        jwt_issuer="https://idp.example",
        jwt_audience="election-api",
    )
    values.update(overrides)
    return Settings(**values)


def test_ops_endpoints_can_be_disabled(monkeypatch):
    import app.main as main_module
    from app.main import create_app

    monkeypatch.setattr(main_module, "get_settings", lambda: _production_settings())
    with TestClient(create_app()) as client:
        assert client.get("/metrics").status_code == 404
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/api/v1/health/live").status_code == 200


def test_ops_endpoints_available_in_development(monkeypatch):
    import app.main as main_module
    from app.core.config import Settings
    from app.main import create_app

    settings = Settings(app_env="development", expose_ops=True, enable_dev_auth=True,
                        jwt_dev_secret="x" * 32)
    monkeypatch.setattr(main_module, "get_settings", lambda: settings)
    with TestClient(create_app()) as client:
        assert client.get("/metrics").status_code == 200
        assert client.get("/docs").status_code == 200


def test_readiness_rejects_schema_behind_head():
    class BehindDB:
        def execute(self, statement):
            if "alembic_version" in str(statement):
                return SimpleNamespace(fetchone=lambda: ("0001_initial",))
            return None

    app.dependency_overrides[get_db] = lambda: BehindDB()
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/health/ready")
            assert response.status_code == 503
            message = response.json()["error"]["message"]
            assert "behind" in message.lower() and "alembic upgrade head" in message
    finally:
        app.dependency_overrides.clear()


def test_expected_schema_head_is_the_latest_migration():
    assert expected_schema_head() == "0005_retrieval_v2"
