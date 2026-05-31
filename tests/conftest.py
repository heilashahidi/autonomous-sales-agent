"""Shared pytest fixtures.

The agent now talks to the LLM through an injected LangChain structured-output
runnable (``sales_agent.providers.chat.build_structured_model``) rather than a
provider SDK. Tests inject ``FakeStructuredRunnable`` in that seat: it has the
same queue ergonomics the old ``MockAnthropicClient`` had (queue a result, queue
a raise) but it returns a validated Pydantic object from ``.invoke(messages)``,
exactly like the real runnable. Queue a dict and it is validated through the
schema (so a malformed dict raises ``ValidationError`` and exercises the retry
path); queue a model instance and it is returned as-is.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

import pytest
from pydantic import BaseModel


@dataclass
class FakeStructuredRunnable:
    """Stand-in for a ``build_structured_model`` runnable bound to ``schema``.

    Satisfies the only method callers use: ``.invoke(messages) -> schema``.
    """

    schema: type[BaseModel]
    queue: list[Any] = field(default_factory=list)
    calls: list[Any] = field(default_factory=list)

    # --- queue API (mirrors the old MockAnthropicClient ergonomics) ---
    def queue_result(self, item: dict[str, Any] | BaseModel) -> None:
        """Queue a result: a dict (validated through the schema on invoke) or a model."""
        self.queue.append(("result", item))

    def queue_results(self, items: Iterable[dict[str, Any] | BaseModel]) -> None:
        for item in items:
            self.queue_result(item)

    def queue_raise(self, exc: Exception) -> None:
        """Queue an exception to raise on the next invoke (provider/parse failure sim)."""
        self.queue.append(("raise", exc))

    # --- Runnable surface used by run_turn / prospect ---
    def invoke(self, messages: Any, config: Any = None, **_: Any) -> BaseModel:
        self.calls.append(messages)
        if not self.queue:
            raise AssertionError("No queued result for this invoke.")
        kind, value = self.queue.pop(0)
        if kind == "raise":
            raise value
        if isinstance(value, BaseModel):
            return value
        # dict → validate through the schema (raises ValidationError on mismatch,
        # which run_turn / the prospect treat as a retryable failure).
        return self.schema.model_validate(value)


@pytest.fixture
def agent_model() -> FakeStructuredRunnable:
    """A fake structured-output runnable bound to the agent's Envelope schema."""
    from sales_agent.contracts.envelope import Envelope

    return FakeStructuredRunnable(Envelope)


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
