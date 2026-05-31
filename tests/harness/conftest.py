"""Shared fixtures for harness tests.

The harness drives two structured-output runnables: the agent (Envelope) and the
synthetic prospect (ProspectReply). Both use the root ``FakeStructuredRunnable``
so tests stay offline. ``run_synthetic_call`` takes the two models separately, so
no single dual-client double is needed anymore.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import FakeStructuredRunnable


@pytest.fixture
def prospect_model() -> FakeStructuredRunnable:
    """A fake structured-output runnable bound to the prospect's ProspectReply schema."""
    from harness.prospect import ProspectReply

    return FakeStructuredRunnable(ProspectReply)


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
