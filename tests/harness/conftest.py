"""Shared fixtures for harness tests.

The root ``tests/conftest.py`` provides ``MockAnthropicClient``, which emits
``emit_envelope`` tool-use blocks (the agent's tool). The prospect LLM uses a
different tool (``prospect_reply``), so harness tests need a mock that emits
that block shape. ``MockProspectClient`` mirrors the root mock's queue API.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import pytest


@dataclass
class _MockMessage:
    content: list[dict[str, Any]]
    stop_reason: str = "tool_use"
    model: str = "claude-sonnet-4-6"


@dataclass
class _MockProspectMessagesAPI:
    canned_replies: list[dict[str, Any]] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)
    raise_on_call: list[Exception | None] = field(default_factory=list)

    def create(self, **kwargs: Any) -> _MockMessage:
        self.calls.append(kwargs)
        if self.raise_on_call:
            exc = self.raise_on_call.pop(0)
            if exc is not None:
                raise exc
        if not self.canned_replies:
            raise AssertionError("No canned prospect_reply queued for this call.")
        reply = self.canned_replies.pop(0)
        return _MockMessage(
            content=[
                {
                    "type": "tool_use",
                    "id": "prospect_tool_1",
                    "name": "prospect_reply",
                    "input": reply,
                }
            ]
        )


@dataclass
class MockProspectClient:
    """Stand-in for ``anthropic.Anthropic`` driving the synthetic prospect."""

    messages: _MockProspectMessagesAPI = field(default_factory=_MockProspectMessagesAPI)

    def queue_reply(self, reply: dict[str, Any]) -> None:
        self.messages.canned_replies.append(reply)

    def queue_replies(self, replies: Iterable[dict[str, Any]]) -> None:
        self.messages.canned_replies.extend(replies)

    def queue_raise(self, exc: Exception) -> None:
        self.messages.raise_on_call.append(exc)

    def queue_raw_block(self, block: dict[str, Any]) -> None:
        """Queue an arbitrary tool_use input dict for malformed-input testing.

        The reply is enqueued as-is, so it can omit required fields to exercise
        the validation-retry path.
        """
        self.messages.canned_replies.append(block)


@pytest.fixture
def mock_prospect_client() -> MockProspectClient:
    return MockProspectClient()


@dataclass
class _DualMessagesAPI:
    """Routes ``messages.create`` to the agent or prospect queue by tool name.

    The harness CLI and orchestrator pass a single client instance for both the
    agent (``emit_envelope``) and the prospect (``prospect_reply``) roles. This
    mock dispatches on the forced ``tool_choice`` name so one client can serve
    both, the way a real ``anthropic.Anthropic`` instance does.
    """

    agent_envelopes: list[dict[str, Any]] = field(default_factory=list)
    prospect_replies: list[dict[str, Any]] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def create(self, **kwargs: Any) -> _MockMessage:
        self.calls.append(kwargs)
        tool_name = kwargs["tool_choice"]["name"]
        if tool_name == "emit_envelope":
            payload = self.agent_envelopes.pop(0)
        elif tool_name == "prospect_reply":
            payload = self.prospect_replies.pop(0)
        else:  # pragma: no cover - defensive
            raise AssertionError(f"unexpected tool {tool_name!r}")
        return _MockMessage(
            content=[{"type": "tool_use", "id": "x", "name": tool_name, "input": payload}]
        )


@dataclass
class MockDualClient:
    """Single mock client serving both agent and prospect tool calls."""

    messages: _DualMessagesAPI = field(default_factory=_DualMessagesAPI)

    def queue_agent(self, *envelopes: dict[str, Any]) -> None:
        self.messages.agent_envelopes.extend(envelopes)

    def queue_prospect(self, *replies: dict[str, Any]) -> None:
        self.messages.prospect_replies.extend(replies)


@pytest.fixture
def mock_dual_client() -> MockDualClient:
    return MockDualClient()


@pytest.fixture
def prospect_reply_factory():
    def _make(
        utterance: str = "Sure.",
        end_call: bool = False,
        end_reason: str | None = None,
        disclosed_objection: bool = False,
        disclosed_true_need: bool = False,
    ) -> dict[str, Any]:
        return {
            "utterance": utterance,
            "end_call": end_call,
            "end_reason": end_reason,
            "disclosed_objection": disclosed_objection,
            "disclosed_true_need": disclosed_true_need,
        }

    return _make
