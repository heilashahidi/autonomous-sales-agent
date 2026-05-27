"""Single-turn agent execution: one LLM call, validated envelope out.

The LLM-binding pattern is Anthropic *tool use with forced tool_choice*, not
``response_format``. The agent is given exactly one tool (``emit_envelope``) whose
``input_schema`` is the cleaned Envelope schema, and ``tool_choice`` forces the
model to call it. This is the production-grade path for guaranteed structured
output on Claude Sonnet 4.6 (resolves the P1 finding flagged during doc review).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ValidationError

from sales_agent.contracts.envelope import Envelope, envelope_tool_input_schema
from sales_agent.contracts.state import AgentState

logger = logging.getLogger(__name__)


DEFAULT_MODEL = "claude-sonnet-4-6"
DEFAULT_MAX_TOKENS = 4096
TOOL_NAME = "emit_envelope"
MAX_VALIDATION_RETRIES = 2


class Turn(BaseModel):
    """A single turn in the running transcript."""

    role: Literal["agent", "prospect"]
    text: str
    turn_index: int


class _AnthropicMessagesAPI(Protocol):
    def create(self, **kwargs: Any) -> Any: ...


class _AnthropicClient(Protocol):
    messages: _AnthropicMessagesAPI


class EnvelopeGenerationError(RuntimeError):
    """Raised when the LLM cannot produce a schema-valid envelope after retries.

    The runner treats this as a terminal ``agent_error`` and writes a partial
    result rather than swallowing the failure (System-Wide Impact: Error propagation).
    """

    def __init__(self, message: str, last_error: ValidationError | None = None) -> None:
        super().__init__(message)
        self.last_error = last_error


@dataclass(frozen=True)
class TurnCallLog:
    """Captured artifact of a single LLM call (success path)."""

    attempt: int
    raw_tool_input: dict[str, Any]


def run_turn(
    prospect_turn: str | None,
    state: AgentState,
    transcript: list[Turn],
    client: _AnthropicClient,
    *,
    system_prompt: str,
    model: str = DEFAULT_MODEL,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    transcript_window: int = 20,
) -> Envelope:
    """Execute one agent turn.

    Args:
        prospect_turn: The prospect's latest utterance, or None for the greeting turn.
        state: Current agent state (post-merge of all prior turns).
        transcript: Running transcript of all prior turns.
        client: Anthropic client (real or mock).
        system_prompt: Assembled system prompt from prompts.loader.
        model: Anthropic model identifier.
        max_tokens: Maximum response tokens.
        transcript_window: Keep at most this many recent turns in the user message
            (older turns are truncated; a marker line preserves count). The greeting
            and most recent turns are always preserved.

    Returns:
        Validated ``Envelope``.

    Raises:
        EnvelopeGenerationError: when the LLM produces schema-violating output
            after ``MAX_VALIDATION_RETRIES`` attempts.
    """
    user_message = _assemble_user_message(prospect_turn, state, transcript, transcript_window)
    tool_spec = _envelope_tool_spec()

    messages: list[dict[str, Any]] = [{"role": "user", "content": user_message}]
    last_error: ValidationError | None = None

    for attempt in range(MAX_VALIDATION_RETRIES + 1):
        response = client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=messages,
            tools=[tool_spec],
            tool_choice={"type": "tool", "name": TOOL_NAME},
        )

        raw_input = _extract_tool_input(response)

        try:
            envelope = Envelope.model_validate(raw_input)
            logger.info("run_turn: validated envelope on attempt %d", attempt + 1)
            return envelope
        except ValidationError as err:
            last_error = err
            logger.warning(
                "run_turn: schema-violation on attempt %d/%d: %s",
                attempt + 1,
                MAX_VALIDATION_RETRIES + 1,
                err,
            )
            messages = _append_retry_addendum(messages, raw_input, err)

    raise EnvelopeGenerationError(
        f"LLM failed to produce a schema-valid envelope after "
        f"{MAX_VALIDATION_RETRIES + 1} attempts",
        last_error=last_error,
    )


def _assemble_user_message(
    prospect_turn: str | None,
    state: AgentState,
    transcript: list[Turn],
    transcript_window: int,
) -> str:
    """Build the user message body. Never echo conversation history inside a JSON field."""
    state_snapshot = state.model_dump_json(indent=2)
    transcript_block = _render_transcript(transcript, transcript_window)
    if prospect_turn is None:
        latest_block = "[greeting turn — no prospect input yet; open the conversation warmly]"
    else:
        latest_block = prospect_turn

    return (
        "Current agent state (cumulative knowledge so far):\n"
        f"<state>\n{state_snapshot}\n</state>\n\n"
        "Conversation transcript so far:\n"
        f"<transcript>\n{transcript_block}\n</transcript>\n\n"
        "Prospect just said:\n"
        f"<latest_prospect_turn>\n{latest_block}\n</latest_prospect_turn>\n\n"
        "Emit the envelope for your next turn using the emit_envelope tool."
    )


def _render_transcript(transcript: list[Turn], window: int) -> str:
    if not transcript:
        return "[no prior turns]"
    if len(transcript) <= window:
        kept = transcript
        truncated = 0
    else:
        kept = transcript[-window:]
        truncated = len(transcript) - window
    lines: list[str] = []
    if truncated:
        lines.append(f"[{truncated} earlier turn(s) truncated]")
    for turn in kept:
        lines.append(f"[Turn {turn.turn_index} {turn.role}]: {turn.text}")
    return "\n".join(lines)


def _envelope_tool_spec() -> dict[str, Any]:
    return {
        "name": TOOL_NAME,
        "description": (
            "Emit the agent's per-turn envelope. Always call this tool exactly "
            "once per turn — never reply with prose outside the tool call."
        ),
        "input_schema": envelope_tool_input_schema(),
    }


def _extract_tool_input(response: Any) -> dict[str, Any]:
    """Pull the ``input`` dict out of the response's tool_use block."""
    content = getattr(response, "content", None)
    if not content:
        raise EnvelopeGenerationError(
            "Response has no content blocks; expected a tool_use block"
        )
    for block in content:
        block_type = _get(block, "type")
        if block_type == "tool_use" and _get(block, "name") == TOOL_NAME:
            tool_input = _get(block, "input")
            if not isinstance(tool_input, dict):
                raise EnvelopeGenerationError(
                    f"tool_use input is not a dict: {tool_input!r}"
                )
            return tool_input
    raise EnvelopeGenerationError(
        f"No tool_use block named {TOOL_NAME!r} in response content"
    )


def _append_retry_addendum(
    messages: list[dict[str, Any]],
    last_raw_input: dict[str, Any] | None,
    error: ValidationError,
) -> list[dict[str, Any]]:
    """Add an assistant + user pair that surfaces the validation error for retry context."""
    addendum_user = (
        "That envelope failed schema validation with the following error. "
        "Re-emit a corrected envelope using the emit_envelope tool. Do not add "
        "narration; just call the tool again with valid input.\n\n"
        f"Validation error:\n{error}"
    )
    new_messages = list(messages)
    new_messages.append(
        {
            "role": "assistant",
            "content": (
                f"[previous attempt produced invalid envelope: {last_raw_input!r}]"
                if last_raw_input is not None
                else "[previous attempt produced no parsable envelope]"
            ),
        }
    )
    new_messages.append({"role": "user", "content": addendum_user})
    return new_messages


def _get(obj: Any, key: str) -> Any:
    """Mock objects use attribute access; real SDK objects use both — handle either."""
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)
