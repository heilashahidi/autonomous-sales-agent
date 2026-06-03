"""Single-turn agent execution: one structured LLM call, validated envelope out.

The LLM binding is a LangChain structured-output runnable (see
``sales_agent.providers.chat.build_structured_model``) bound to the ``Envelope``
schema via tool-calling. The runnable is injected, so this module is
provider-agnostic (OpenAI or Anthropic) and trivially testable with a fake
runnable. Validation failures retry with a correction message; exhaustion raises
``EnvelopeGenerationError``, which the runner turns into an ``agent_error`` artifact.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from pydantic import BaseModel, ConfigDict, ValidationError

from sales_agent.contracts.envelope import Envelope
from sales_agent.contracts.state import AgentState

logger = logging.getLogger(__name__)


# Informational defaults; the actual model/provider is chosen where the runnable
# is built (CLI / harness). Kept for callers that surface a default in help text.
DEFAULT_MODEL = "gpt-4o"
DEFAULT_MAX_TOKENS = 4096
MAX_VALIDATION_RETRIES = 2

# A runnable that maps a list of chat messages to a validated Envelope.
EnvelopeModel = Runnable[list[BaseMessage], Envelope]


class Turn(BaseModel):
    """A single immutable turn in the running transcript.

    Frozen so a prospect_callback cannot mutate a transcript it received from
    the runner (defensive against harness/callback bugs).
    """

    model_config = ConfigDict(frozen=True)

    role: Literal["agent", "prospect"]
    text: str
    turn_index: int


class EnvelopeGenerationError(RuntimeError):
    """Raised when the LLM cannot produce a schema-valid envelope after retries.

    The runner treats this as a terminal ``agent_error`` and writes a partial
    result rather than swallowing the failure (System-Wide Impact: Error propagation).
    """

    def __init__(self, message: str, last_error: ValidationError | None = None) -> None:
        super().__init__(message)
        self.last_error = last_error


def run_turn(
    prospect_turn: str | None,
    state: AgentState,
    transcript: list[Turn],
    model: EnvelopeModel,
    *,
    system_prompt: str,
    transcript_window: int = 20,
    prior_transcript: list[Turn] | None = None,
) -> Envelope:
    """Execute one agent turn.

    Args:
        prospect_turn: The prospect's latest utterance, or None for the greeting turn.
        state: Current agent state (post-merge of all prior turns).
        transcript: Running transcript of all prior turns.
        model: Injected LangChain structured-output runnable bound to ``Envelope``.
        system_prompt: Assembled system prompt from prompts.loader.
        transcript_window: Keep at most this many recent turns in the user message
            (older turns are truncated; a marker line preserves count).
        prior_transcript: Turns carried over from EARLIER calls with this lead
            (cross-call memory). Rendered as a separate ``<prior_call_history>``
            block so the agent has continuity without polluting the current call's
            turn indices. ``None``/empty for a first-time lead.

    Returns:
        Validated ``Envelope``.

    Raises:
        EnvelopeGenerationError: when the model produces schema-violating output
            after ``MAX_VALIDATION_RETRIES`` attempts, or the provider call fails.
    """
    user_message = _assemble_user_message(
        prospect_turn, state, transcript, transcript_window, prior_transcript
    )
    messages: list[BaseMessage] = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_message),
    ]
    last_error: ValidationError | None = None

    for attempt in range(MAX_VALIDATION_RETRIES + 1):
        # Provider/network failures are terminal — wrap so the runner writes an
        # agent_error artifact instead of crashing with a raw traceback. Parse and
        # schema-validation failures are retryable (the model can self-correct).
        try:
            envelope = model.invoke(messages)
        except (ValidationError, OutputParserException) as err:
            last_error = err if isinstance(err, ValidationError) else last_error
            logger.warning(
                "run_turn: structured-output failure on attempt %d/%d: %s",
                attempt + 1,
                MAX_VALIDATION_RETRIES + 1,
                err,
            )
            messages = _append_retry_addendum(messages, err)
            continue
        except Exception as call_exc:  # provider/SDK/network error — terminal
            raise EnvelopeGenerationError(
                f"Model call failed: {type(call_exc).__name__}: {call_exc}"
            ) from call_exc

        # ``with_structured_output`` returns ``None`` if the model declines to call
        # the tool — treat as a retryable empty result rather than returning None.
        if envelope is None:
            logger.warning(
                "run_turn: model returned no structured output on attempt %d/%d",
                attempt + 1,
                MAX_VALIDATION_RETRIES + 1,
            )
            messages = _append_retry_addendum(messages, "model returned no envelope")
            continue

        logger.info("run_turn: validated envelope on attempt %d", attempt + 1)
        return envelope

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
    prior_transcript: list[Turn] | None = None,
) -> str:
    """Build the user message body. Never echo conversation history inside a JSON field."""
    state_snapshot = state.model_dump_json(indent=2)

    # Avoid duplicating the latest prospect turn — the conversation runner
    # appends it before calling run_turn, but it's about to be highlighted in
    # the latest_prospect_turn block. Render history *before* the latest input.
    if (
        prospect_turn is not None
        and transcript
        and transcript[-1].role == "prospect"
        and transcript[-1].text == prospect_turn
    ):
        history = transcript[:-1]
    else:
        history = transcript

    transcript_block = _render_transcript(history, transcript_window)
    if prospect_turn is None:
        latest_block = "[greeting turn — no prospect input yet; open the conversation warmly]"
    else:
        latest_block = prospect_turn

    # Cross-call memory: prior calls render as their own block, ahead of this call's
    # state + transcript, so the agent has continuity ("when we last spoke...") and
    # the state snapshot already reflects what those calls captured (skip-when-known).
    prior_block = ""
    if prior_transcript:
        prior_rendered = _render_transcript(prior_transcript, transcript_window)
        prior_block = (
            "History carried over from earlier call(s) with this same lead. Use it for "
            "continuity and do NOT re-ask for facts already in <state>:\n"
            f"<prior_call_history>\n{prior_rendered}\n</prior_call_history>\n\n"
        )

    return (
        f"{prior_block}"
        "Current agent state (cumulative knowledge so far):\n"
        f"<state>\n{state_snapshot}\n</state>\n\n"
        "Conversation transcript so far:\n"
        f"<transcript>\n{transcript_block}\n</transcript>\n\n"
        "Prospect just said:\n"
        f"<latest_prospect_turn>\n{latest_block}\n</latest_prospect_turn>\n\n"
        "Emit the envelope for your next turn."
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


def _append_retry_addendum(
    messages: list[BaseMessage],
    error: Any,
) -> list[BaseMessage]:
    """Add an assistant + user pair that surfaces the error to the model for retry."""
    new_messages = list(messages)
    new_messages.append(
        AIMessage(content="[previous attempt produced an invalid or empty envelope]")
    )
    new_messages.append(
        HumanMessage(
            content=(
                "Your previous response could not be processed. The reason is below. "
                "Emit a valid envelope. Do not add narration.\n\n"
                f"Error:\n{error}"
            )
        )
    )
    return new_messages
