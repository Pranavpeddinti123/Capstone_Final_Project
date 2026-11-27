from fastapi.testclient import TestClient

from app.main import create_app


def test_health_reports_ready_and_version() -> None:
    response = TestClient(create_app()).get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "version": "0.1.0"}


def test_unknown_route_uses_structured_error_shape() -> None:
    response = TestClient(create_app()).get("/api/v1/not-present")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["message"]
    assert "correlationId" in body["error"]
