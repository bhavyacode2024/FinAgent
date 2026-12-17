"""Tests for application health check endpoint."""

from fastapi.testclient import TestClient


def test_health_check_returns_200(client: TestClient) -> None:
    """Verify that /health responds with 200 OK and expected payload."""
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "healthy"
    assert payload["service"] == "FinAgent"
    assert payload["version"] == "0.1.0"
    assert payload["environment"] == "testing"


def test_unknown_endpoint_returns_404(client: TestClient) -> None:
    """Verify standard 404 behavior for undeclared routes."""
    response = client.get("/non-existent-route")
    assert response.status_code == 404
