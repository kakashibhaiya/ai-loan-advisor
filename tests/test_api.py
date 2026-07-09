"""API/integration tests via FastAPI's TestClient.

The LLM is stubbed (dependency override) so tests are fast, deterministic, and offline —
we assert the *wiring*, auth boundary, and grounding inputs, not the model's prose.
"""

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_llm_service
from app.main import app
from app.services.store import InMemoryRepository, get_repository


class StubLLM:
    """Records what it was asked and returns a canned, deterministic reply."""

    last_recommendation = None

    def advise(self, user_message, catalog, recommendation, history):
        StubLLM.last_recommendation = recommendation
        return "Stubbed grounded reply. Final approval depends on underwriting."


@pytest.fixture
def client():
    # Fresh repository per test (isolation) + stubbed LLM.
    repo = InMemoryRepository()
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_llm_service] = lambda: StubLLM()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _session(client, user_id="u1"):
    r = client.post("/api/session", json={"user_id": user_id})
    assert r.status_code == 200
    return r.json()["token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


PROFILE = {
    "loan_amount": 500000, "purpose": "debt_consolidation", "monthly_income": 80000,
    "existing_emi": 5000, "preferred_tenure": 36, "employment_type": "salaried",
    "risk_profile": "medium",
}


def test_health():
    with TestClient(app) as c:
        assert c.get("/health").json()["status"] == "ok"


def test_catalog_is_public(client):
    r = client.get("/api/catalog")
    assert r.status_code == 200
    assert len(r.json()["catalog"]) == 6


def test_recommend_requires_auth(client):
    # missing bearer -> unauthorized (401/403 depending on FastAPI version)
    assert client.post("/api/recommend", json=PROFILE).status_code in (401, 403)


def test_recommend_rejects_bad_token(client):
    r = client.post("/api/recommend", json=PROFILE, headers=_auth("sess_bogus"))
    assert r.status_code == 401


def test_full_flow_recommend_then_chat(client):
    token = _session(client)
    rec = client.post("/api/recommend", json=PROFILE, headers=_auth(token))
    assert rec.status_code == 200
    assert rec.json()["best_product_id"] == "personal_loan"

    chat = client.post("/api/chat", json={"message": "which is cheapest?"}, headers=_auth(token))
    assert chat.status_code == 200
    assert "underwriting" in chat.json()["reply"].lower()
    # LLM was grounded on the stored recommendation, not raw user text
    assert StubLLM.last_recommendation.best_product_id == "personal_loan"


def test_chat_before_profile_is_rejected(client):
    token = _session(client)
    r = client.post("/api/chat", json={"message": "hi"}, headers=_auth(token))
    assert r.status_code == 400


def test_data_isolation_between_users(client):
    # user A submits a profile; user B must not see A's recommendation.
    token_a = _session(client, "alice")
    client.post("/api/recommend", json=PROFILE, headers=_auth(token_a))
    token_b = _session(client, "bob")
    # bob never submitted -> chat blocked; summary 400
    assert client.get("/api/summary", headers=_auth(token_b)).status_code == 400
    assert client.get("/api/summary", headers=_auth(token_a)).status_code == 200


def test_invalid_profile_returns_422(client):
    token = _session(client)
    bad = {**PROFILE, "loan_amount": -100}
    assert client.post("/api/recommend", json=bad, headers=_auth(token)).status_code == 422


def test_summary_download(client):
    token = _session(client)
    client.post("/api/recommend", json=PROFILE, headers=_auth(token))
    r = client.get("/api/summary", headers=_auth(token))
    assert r.status_code == 200
    assert "RECOMMENDATION SUMMARY" in r.text
    assert "DISCLAIMER" in r.text
