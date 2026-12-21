"""Real-model mode end to end, against a local stand-in for the OpenAI API (no key, no network).

This is not a test of answer quality (the stand-in is rule-based). It proves the real-model path is wired correctly:
ChatOpenAI with a custom base URL, structured outputs, the whole agent loop, streaming, and (the important one)
that text a person may not read is never sent to the model.
"""
import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.openai_mock import MockOpenAI


@pytest.fixture()
def real_client(settings, monkeypatch):
    monkeypatch.setenv("LLM_MODE", "openai")
    with MockOpenAI() as mock:
        app = create_app(replace(settings, openai_api_key="sk-not-a-real-key", openai_base_url=mock.base_url,
                                 embeddings="hashing", openai_model="mock-model"))
        yield TestClient(app), mock


def _ask(client, question):
    r = client.post("/api/chat", json={"question": question})
    assert r.status_code == 200, r.text
    return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


def _login(client, email):
    assert client.post("/api/auth/login", json={"email": email, "password": "test-password-123"}).status_code == 200


def test_real_mode_runs_the_whole_agent_through_the_openai_client(real_client):
    client, mock = real_client
    assert client.get("/api/ready").json() == {"ok": True, "llmMode": "openai"}
    _login(client, "alice@acme.test")
    events = _ask(client, "How many days of paid time off do I get each year?")
    nodes = [e["node"] for e in events if e["type"] == "step"]
    assert {"route_question", "retrieve", "grade_documents", "generate", "verify_answer"} <= set(nodes)
    final = events[-1]
    assert final["type"] == "final" and final["outcome"] == "answered"
    assert "Paid Time Off Policy" in json.dumps(final["citations"])
    assert len(mock.prompts) >= 4  # route, grade, generate, verify all went through the OpenAI client
    assert _ask(client, "Hello there!")[-1]["outcome"] == "direct"


def test_in_real_mode_text_a_person_may_not_read_never_reaches_the_model(real_client):
    client, mock = real_client
    _login(client, "alice@acme.test")  # employee
    for question in ["What is the CEO's base salary?", "Is the customer support team being reorganised or merged?",
                     "What is the budget for the executive offsite in Lisbon?"]:
        _ask(client, question)
    seen = " ".join(mock.prompts)
    for secret in ["merged into the success team", "85,000 USD", "Retention bonuses of 3,000 USD"]:
        assert secret not in seen, secret
    assert len(mock.prompts) >= 3  # and the model really was called, so the check above is not vacuous

    client.post("/api/auth/logout")
    _login(client, "hannah@acme.test")  # HR may read the reorganisation plan, so it IS shown to the model for her
    _ask(client, "Is the customer support team being reorganised or merged?")
    assert "merged into the success team" in " ".join(mock.prompts)


def test_real_mode_survives_the_model_server_being_down_without_leaking_details(settings, monkeypatch):
    monkeypatch.setenv("LLM_MODE", "openai")
    app = create_app(replace(settings, openai_api_key="sk-x", openai_base_url="http://127.0.0.1:9/v1",
                             embeddings="hashing"))
    client = TestClient(app)
    _login(client, "alice@acme.test")
    events = _ask(client, "How many days of paid time off do I get?")
    assert events[-1] == {"type": "error", "message": "Something went wrong while answering. Please try again."}
    assert "sk-x" not in json.dumps(events)  # the key never appears in what the browser receives
    client.post("/api/auth/logout")
    _login(client, "ada@acme.test")
    entry = client.get("/api/audit").json()["entries"][0]
    assert entry["outcome"] == "error" and entry["answer"] == "Error: OpenAIConnectionError"  # the type only, no provider text
