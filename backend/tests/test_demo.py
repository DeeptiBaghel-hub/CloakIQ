"""The public demo runs on a scripted model; its router must not mistake real questions for greetings."""
import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document

from app.demo import build_demo_chains
from app.main import create_app


@pytest.mark.parametrize("question", [
    "Hiring process for engineers?", "Highest salary band?", "History of the on-call policy",
    "Thanksgiving holiday policy", "Heyday bonus rules",
])
def test_real_questions_that_merely_start_with_hi_or_thanks_are_retrieved(question):
    assert build_demo_chains().route(question).route == "retrieve"


@pytest.mark.parametrize("greeting", ["hi", "Hi there!", "hello", "  Hello, who are you?", "hey", "Thanks!", "thank you"])
def test_actual_greetings_are_answered_directly(greeting):
    assert build_demo_chains().route(greeting).route == "direct"


def test_demo_mode_ignores_an_embeddings_setting_that_does_not_match_its_offline_vectors(settings, monkeypatch):
    monkeypatch.setenv("LLM_MODE", "demo")
    app = create_app(replace(settings, embeddings="openai"))
    client = TestClient(app)
    assert client.get("/api/ready").json() == {"ok": True, "llmMode": "demo"}
    assert app.state.store._collection.name == "clearance_hashing_v2"
    assert client.post("/api/auth/login", json={"email": "alice@acme.test", "password": "test-password-123"}).status_code == 200
    r = client.post("/api/chat", json={"question": "Hiring process for engineers?"})
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert any(e["type"] == "step" and e["node"] == "retrieve" for e in events)  # went to the documents


def test_demo_grader_rejects_weakly_related_documents():
    chains = build_demo_chains()
    documents = [
        Document(
            page_content="Full-time employees at Acme receive 24 days of paid time off.",
            metadata={"title": "Paid Time Off Policy"},
        ),
    ]

    grades = chains.grade(
        "What travel approval is required for the Acme engineering offsite?",
        documents,
    )

    assert grades.relevant == []
