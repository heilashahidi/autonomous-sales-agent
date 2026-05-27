"""Shared pytest fixtures."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

import pytest


@dataclass
class _MockMessage:
    """Stand-in for the Anthropic SDK's Message response object."""

    content: list[dict[str, Any]]
    stop_reason: str = "end_turn"
    model: str = "claude-sonnet-4-6"


@dataclass
class _MockMessagesAPI:
    """Stand-in for `client.messages`. Returns canned tool-use envelopes."""

    canned_envelopes: list[dict[str, Any]] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)
    raise_on_call: list[Exception | None] = field(default_factory=list)

    def create(self, **kwargs: Any) -> _MockMessage:
        self.calls.append(kwargs)
        if self.raise_on_call:
            exc = self.raise_on_call.pop(0)
            if exc is not None:
                raise exc
        if not self.canned_envelopes:
            raise AssertionError("No canned envelope queued for this call.")
        envelope = self.canned_envelopes.pop(0)
        return _MockMessage(
            content=[
                {
                    "type": "tool_use",
                    "id": "msg_tool_1",
                    "name": "emit_envelope",
                    "input": envelope,
                }
            ],
            stop_reason="tool_use",
        )


@dataclass
class MockAnthropicClient:
    """Stand-in for `anthropic.Anthropic`."""

    messages: _MockMessagesAPI = field(default_factory=_MockMessagesAPI)

    def queue_envelope(self, envelope: dict[str, Any]) -> None:
        self.messages.canned_envelopes.append(envelope)

    def queue_envelopes(self, envelopes: Iterable[dict[str, Any]]) -> None:
        self.messages.canned_envelopes.extend(envelopes)

    def queue_raise(self, exc: Exception) -> None:
        self.messages.raise_on_call.append(exc)

    def queue_skip(self) -> None:
        """Queue a 'no exception' marker so a subsequent queue_raise targets a later call."""
        self.messages.raise_on_call.append(None)


@pytest.fixture
def mock_anthropic_client() -> MockAnthropicClient:
    """Return a fresh mock Anthropic client with no queued envelopes.

    Tests queue envelopes via `client.queue_envelope(...)` and exceptions via
    `client.queue_raise(...)`. The mock records every `messages.create(**kwargs)`
    call so assertions can inspect prompt assembly.
    """
    return MockAnthropicClient()


@pytest.fixture
def envelope_factory() -> Callable[..., dict[str, Any]]:
    """Build a minimal valid envelope dict for tests.

    Usage::

        env = envelope_factory(text="hi", events=[{"type": "book_trial"}])
    """

    def _make(
        text: str = "",
        events: list[dict[str, Any]] | None = None,
        state_updates: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "text": text,
            "events": events or [],
            "state_updates": state_updates or {},
        }

    return _make


def _envelope_to_json(envelope: dict[str, Any]) -> str:
    """Serialize an envelope dict to a JSON string (helper for assertions)."""
    return json.dumps(envelope, sort_keys=True)
