from fastapi.testclient import TestClient
import pytest

from api.main import create_app


class _StubAgent:
    def run(self, question: str) -> dict:
        if "drop table" in question.lower():
            return {
                "question": question,
                "selected_tables": ["orders"],
                "generated_sql": "DROP TABLE orders",
                "explanation": "",
                "guardrail_error": "Forbidden SQL operation detected: Drop.",
                "db_error": None,
                "retry_count": 0,
                "rows": [],
                "chart_config": {"type": "table", "x_key": None, "y_key": None},
                "insight": "",
                "latency_ms": 12.5,
                "model_used": "stub-model",
            }
        return {
            "question": question,
            "selected_tables": ["customers"],
            "generated_sql": "SELECT segment, COUNT(*) AS cnt FROM customers GROUP BY segment LIMIT 100",
            "explanation": "Counts customers by segment.",
            "guardrail_error": None,
            "db_error": None,
            "retry_count": 0,
            "rows": [{"segment": "Enterprise", "cnt": 40}],
            "chart_config": {"type": "bar", "x_key": "segment", "y_key": "cnt"},
            "insight": "Enterprise has 40 customers.",
            "latency_ms": 25.0,
            "model_used": "stub-model",
        }


@pytest.fixture()
def client() -> TestClient:
    app = create_app()
    app.state.agent = _StubAgent()
    return TestClient(app)


def _login(client: TestClient, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def test_health_endpoint_is_public(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["db_connected"] is True


def test_unauthenticated_requests_return_401(client: TestClient) -> None:
    for method, path in [
        ("GET", "/api/schema"),
        ("POST", "/api/ask"),
        ("GET", "/api/admin/audit-logs"),
        ("GET", "/api/admin/security-events"),
    ]:
        res = client.request(method, path, json={"question": "test query"} if method == "POST" else None)
        assert res.status_code == 401


def test_invalid_token_and_bad_login_return_401(client: TestClient) -> None:
    bad_login = client.post("/api/auth/login", json={"username": "analyst_demo", "password": "wrong"})
    assert bad_login.status_code == 401

    bad_token = client.get("/api/schema", headers={"Authorization": "Bearer invalid.jwt.token"})
    assert bad_token.status_code == 401


def test_analyst_can_query_but_cannot_access_admin_routes(client: TestClient) -> None:
    token = _login(client, "analyst_demo", "analyst123")
    headers = {"Authorization": f"Bearer {token}"}

    schema_res = client.get("/api/schema", headers=headers)
    assert schema_res.status_code == 200
    assert len(schema_res.json()["tables"]) == 6

    ask_res = client.post("/api/ask", headers=headers, json={"question": "How many customers per segment?"})
    assert ask_res.status_code == 200
    assert ask_res.json()["status"] == "success"

    assert client.get("/api/admin/audit-logs", headers=headers).status_code == 403
    assert client.get("/api/admin/security-events", headers=headers).status_code == 403


def test_admin_can_access_audit_and_security_events(client: TestClient) -> None:
    analyst_token = _login(client, "analyst_demo", "analyst123")
    client.post(
        "/api/ask",
        headers={"Authorization": f"Bearer {analyst_token}"},
        json={"question": "Please DROP TABLE orders"},
    )

    admin_token = _login(client, "admin_demo", "admin123")
    headers = {"Authorization": f"Bearer {admin_token}"}

    audit_res = client.get("/api/admin/audit-logs", headers=headers)
    assert audit_res.status_code == 200
    assert len(audit_res.json()["logs"]) >= 1

    sec_res = client.get("/api/admin/security-events", headers=headers)
    assert sec_res.status_code == 200
    assert any(ev["status"] == "blocked" for ev in sec_res.json()["events"])


def test_ask_validates_question_length(client: TestClient) -> None:
    token = _login(client, "analyst_demo", "analyst123")
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/ask", headers=headers, json={"question": "hi"}).status_code == 422
    assert client.post("/api/ask", headers=headers, json={"question": "a" * 501}).status_code == 422
