"""Shared Anthropic-client Protocol — single definition consumed by core and CLI."""

from __future__ import annotations

from typing import Any, Protocol


class AnthropicMessagesAPI(Protocol):
    """The ``messages`` attribute on the Anthropic client."""

    def create(self, **kwargs: Any) -> Any: ...


class AnthropicClient(Protocol):
    """Structural type matching ``anthropic.Anthropic`` and the test mock."""

    messages: AnthropicMessagesAPI
