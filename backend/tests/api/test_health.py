from fastapi.testclient import TestClient

from app.api.dependencies import get_db
from app.main import app


class DB:
    def execute(self, statement):
        assert str(statement) == "SELECT 1"


def test_live_ready_and_metrics():
    app.dependency_overrides[get_db] = lambda: DB()
    try:
        with TestClient(app) as client:
            live = client.get("/api/v1/health/live", headers={"X-Request-ID": "test-123"})
            assert live.status_code == 200
            assert live.json() == {"data": {"status": "ok"}, "request_id": "test-123"}
            assert live.headers["X-Request-ID"] == "test-123"
            assert client.get("/api/v1/health/ready").json()["data"]["status"] == "ready"
            assert "api_requests_total" in client.get("/metrics").text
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
