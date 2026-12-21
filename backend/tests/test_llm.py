"""The real model is built from settings in one place (used by the API and the answer eval)."""
from dataclasses import replace

import pytest

from app.llm import make_llm


def test_missing_key_gives_a_clear_error(settings):
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        make_llm(replace(settings, openai_api_key=None))


def test_model_settings_and_safety_limits_are_passed_through(settings, monkeypatch):
    made = {}

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            made.update(kwargs)

    monkeypatch.setattr("langchain_openai.ChatOpenAI", FakeChatOpenAI)
    make_llm(replace(settings, openai_api_key="sk-test", openai_model="gpt-4o-mini", openai_base_url=None))
    assert made == {"model": "gpt-4o-mini", "temperature": 0, "api_key": "sk-test", "timeout": 60, "max_retries": 2}

    made.clear()
    make_llm(replace(settings, openai_api_key="key", openai_model="some-model", openai_base_url="https://api.example.com/v1"))
    assert made["base_url"] == "https://api.example.com/v1" and made["model"] == "some-model"


def test_real_mode_refuses_to_start_without_a_key(settings, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("LLM_MODE", "openai")
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        create_app(replace(settings, openai_api_key=None, embeddings="hashing"))


def test_daily_cap_and_base_url_come_from_the_environment(monkeypatch, tmp_path):
    from app.config import Settings

    monkeypatch.setenv("DAILY_QUESTION_LIMIT", "42")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "x.db"))
    s = Settings.from_env()
    assert s.daily_question_limit == 42 and s.openai_base_url == "https://api.example.com/v1"
    monkeypatch.delenv("OPENAI_BASE_URL")
    monkeypatch.delenv("DAILY_QUESTION_LIMIT")
    assert Settings.from_env().daily_question_limit == 300 and Settings.from_env().openai_base_url is None
