from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app


def test_health_returns_ok_and_version() -> None:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(llm_provider="fake")
    client = TestClient(app)

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.1.0", "guides": False}


def test_health_says_guides_are_on_with_a_groq_key() -> None:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(llm_provider="gemini", groq_api_key="test-key")

    assert TestClient(app).get("/api/v1/health").json()["guides"] is True


def test_health_says_guides_are_off_with_the_fake_llm() -> None:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(llm_provider="fake", groq_api_key="test-key")

    assert TestClient(app).get("/api/v1/health").json()["guides"] is False


def test_unknown_route_is_404() -> None:
    client = TestClient(create_app())

    assert client.get("/api/v1/does-not-exist").status_code == 404


def test_cors_allows_frontend_origin() -> None:
    client = TestClient(create_app())

    response = client.options(
        "/api/v1/health",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
    )

    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_health_response_matches_the_contract_model() -> None:
    from app.contracts_gen.health_schema import HealthResponse

    client = TestClient(create_app())

    body = HealthResponse.model_validate(client.get("/api/v1/health").json())

    assert body.status == "ok"
