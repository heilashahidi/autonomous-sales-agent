"""Tests for the provider-agnostic chat factory (Layer 1, U1).

Network-free: chat models are constructed with dummy keys (construction does not
call out), and we assert wiring/types rather than invoking the models.
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from sales_agent.providers import chat
from sales_agent.providers.chat import (
    DEFAULT_PROVIDER,
    PROVIDER_ENV_VAR,
    ProviderError,
    build_chat_model,
    build_structured_model,
    resolve_provider,
)


class _Schema(BaseModel):
    value: str


# --- resolve_provider ---------------------------------------------------------


def test_default_provider_when_unset(monkeypatch):
    monkeypatch.delenv(PROVIDER_ENV_VAR, raising=False)
    assert resolve_provider() == DEFAULT_PROVIDER == "openai"


def test_explicit_arg_wins_over_env(monkeypatch):
    monkeypatch.setenv(PROVIDER_ENV_VAR, "anthropic")
    assert resolve_provider("openai") == "openai"


def test_env_used_when_no_arg(monkeypatch):
    monkeypatch.setenv(PROVIDER_ENV_VAR, "anthropic")
    assert resolve_provider() == "anthropic"


def test_case_insensitive(monkeypatch):
    monkeypatch.delenv(PROVIDER_ENV_VAR, raising=False)
    assert resolve_provider("OpenAI") == "openai"


def test_unknown_provider_raises(monkeypatch):
    monkeypatch.delenv(PROVIDER_ENV_VAR, raising=False)
    with pytest.raises(ProviderError) as exc:
        resolve_provider("gemini")
    assert "gemini" in str(exc.value)


# --- build_chat_model ---------------------------------------------------------


def test_build_openai_model_type():
    from langchain_openai import ChatOpenAI

    m = build_chat_model(provider="openai", api_key="sk-test-dummy")
    assert isinstance(m, ChatOpenAI)


def test_build_anthropic_model_type():
    from langchain_anthropic import ChatAnthropic

    m = build_chat_model(provider="anthropic", api_key="sk-ant-test-dummy")
    assert isinstance(m, ChatAnthropic)


def test_default_model_applied_per_provider():
    m = build_chat_model(provider="anthropic", api_key="x")
    # The default Anthropic model is wired through.
    assert "claude" in (getattr(m, "model", "") or getattr(m, "model_name", "")).lower()


def test_explicit_model_override():
    m = build_chat_model(provider="openai", model="gpt-4o-mini", api_key="x")
    assert "gpt-4o-mini" in (getattr(m, "model_name", "") or getattr(m, "model", ""))


# --- build_structured_model ---------------------------------------------------


def test_structured_model_returns_runnable():
    from langchain_core.runnables import Runnable

    runnable = build_structured_model(_Schema, provider="openai", api_key="x")
    assert isinstance(runnable, Runnable)


def test_structured_model_unknown_provider_raises():
    with pytest.raises(ProviderError):
        build_structured_model(_Schema, provider="nope", api_key="x")
