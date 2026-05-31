"""LangChain-backed, provider-agnostic structured-output models.

``build_structured_model(schema, provider=...)`` returns a runnable that takes a
list of chat messages and returns a validated instance of ``schema``. LangChain's
``with_structured_output`` owns the tool-calling + parsing the agent used to do by
hand. Swapping ``provider`` between "openai" and "anthropic" is the only change
needed to move the whole agent between providers.
"""

from __future__ import annotations

import os
from typing import Any, TypeVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import Runnable
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

SUPPORTED_PROVIDERS = ("openai", "anthropic")
DEFAULT_PROVIDER = "openai"
PROVIDER_ENV_VAR = "SALES_AGENT_PROVIDER"

# Sensible current defaults; callers may override per call.
DEFAULT_MODELS = {
    "openai": "gpt-4o",
    "anthropic": "claude-sonnet-4-6",
}
DEFAULT_TEMPERATURE = 0.0


class ProviderError(ValueError):
    """Raised when an unknown or unsupported provider is requested."""


def resolve_provider(provider: str | None = None) -> str:
    """Resolve the provider name: explicit arg, then env, then the default.

    Raises ProviderError on an unsupported value so a typo fails loudly instead
    of silently falling back.
    """
    chosen = (provider or os.environ.get(PROVIDER_ENV_VAR) or DEFAULT_PROVIDER).lower()
    if chosen not in SUPPORTED_PROVIDERS:
        raise ProviderError(
            f"Unsupported provider {chosen!r}. Supported: {', '.join(SUPPORTED_PROVIDERS)}."
        )
    return chosen


def build_chat_model(
    *,
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    temperature: float = DEFAULT_TEMPERATURE,
) -> BaseChatModel:
    """Construct the LangChain chat model for the resolved provider.

    ``api_key`` falls back to the provider's conventional env var (handled by the
    LangChain integration) when not passed. Construction does not make a network
    call; the first request does.
    """
    resolved = resolve_provider(provider)
    chosen_model = model or DEFAULT_MODELS[resolved]

    if resolved == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=chosen_model,
            temperature=temperature,
            api_key=api_key or os.environ.get("OPENAI_API_KEY"),
        )

    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(
        model=chosen_model,
        temperature=temperature,
        api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"),
    )


def build_structured_model(
    schema: type[T],
    *,
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    temperature: float = DEFAULT_TEMPERATURE,
) -> Runnable[Any, T]:
    """Return a runnable that maps chat messages to a validated ``schema`` instance.

    Usage:
        model = build_structured_model(Envelope, provider="openai")
        envelope = model.invoke([SystemMessage(...), HumanMessage(...)])
    """
    chat = build_chat_model(
        provider=provider, model=model, api_key=api_key, temperature=temperature
    )
    return chat.with_structured_output(schema)
