"""LLM-backed synthetic prospect: a ``ProspectCallback`` for the agent's runner.

The prospect LLM mirrors the agent's structured-output pattern
(``sales_agent.core.turn``): one tool (``prospect_reply``) with a closed input
schema, forced ``tool_choice``, and retry-on-validation-error. The prospect is
seeded with exactly one persona's hidden profile and reveal rules and plays that
person for one call.

The returned object is callable — it satisfies ``ProspectCallback`` — and also
records, per prospect turn, whether the hidden objection or true need was
disclosed. The harness runner reads ``.disclosures`` after the call so the scorer
can flag a first-turn realism leak.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from harness.persona import Persona
from sales_agent.client import AnthropicClient
from sales_agent.core.turn import Turn

logger = logging.getLogger(__name__)


DEFAULT_MODEL = "claude-sonnet-4-6"
DEFAULT_MAX_TOKENS = 1024
PROSPECT_TOOL_NAME = "prospect_reply"
MAX_VALIDATION_RETRIES = 2

_PROMPT_PATH = Path(__file__).parent / "prompts" / "prospect_system.md"


class ProspectReply(BaseModel):
    """Validated shape of the prospect LLM's per-turn tool call."""

    model_config = ConfigDict(extra="forbid")

    utterance: str
    end_call: bool = False
    end_reason: str | None = None
    disclosed_objection: bool = False
    disclosed_true_need: bool = False


@dataclass
class ProspectDisclosure:
    """Record of what the prospect disclosed on a single prospect turn."""

    turn_index: int
    disclosed_objection: bool
    disclosed_true_need: bool


class ProspectGenerationError(RuntimeError):
    """Raised when the prospect LLM cannot produce a valid reply after retries.

    The message is prefixed so that when the conversation runner records this as
    an ``agent_error`` termination, the error string makes clear the failure was
    prospect-side, not agent-side.
    """

    def __init__(self, message: str, last_error: ValidationError | None = None) -> None:
        super().__init__(f"Prospect LLM: {message}")
        self.last_error = last_error


class SyntheticProspect:
    """A callable synthetic prospect bound to one persona for one call.

    Implements the ``ProspectCallback`` protocol (``__call__(transcript) -> str | None``):
    returns the prospect's next utterance, or ``None`` when a reveal rule's
    call-ending trigger fires (the runner maps this to ``prospect_ended``).
    """

    def __init__(
        self,
        persona: Persona,
        client: AnthropicClient,
        *,
        model: str = DEFAULT_MODEL,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> None:
        self.persona = persona
        self.client = client
        self.model = model
        self.max_tokens = max_tokens
        self.system_prompt = build_prospect_system_prompt(persona)
        self.disclosures: list[ProspectDisclosure] = []

    def __call__(self, transcript: list[Turn]) -> str | None:
        turn_index = len(transcript)
        reply = self._run_prospect_turn(transcript)
        self.disclosures.append(
            ProspectDisclosure(
                turn_index=turn_index,
                disclosed_objection=reply.disclosed_objection,
                disclosed_true_need=reply.disclosed_true_need,
            )
        )
        if reply.end_call:
            logger.info(
                "synthetic prospect ended call at turn %d: %s",
                turn_index,
                reply.end_reason or "(no reason given)",
            )
            return None
        return reply.utterance

    def _run_prospect_turn(self, transcript: list[Turn]) -> ProspectReply:
        user_message = _render_conversation_for_prospect(transcript)
        tool_spec = _prospect_tool_spec()
        messages: list[dict[str, Any]] = [{"role": "user", "content": user_message}]
        last_error: ValidationError | None = None

        for attempt in range(MAX_VALIDATION_RETRIES + 1):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    system=self.system_prompt,
                    messages=messages,
                    tools=[tool_spec],
                    tool_choice={"type": "tool", "name": PROSPECT_TOOL_NAME},
                )
            except Exception as sdk_exc:
                raise ProspectGenerationError(
                    f"API call failed: {type(sdk_exc).__name__}: {sdk_exc}"
                ) from sdk_exc

            try:
                raw_input = _extract_tool_input(response)
                reply = ProspectReply.model_validate(raw_input)
                logger.info("prospect reply validated on attempt %d", attempt + 1)
                return reply
            except ValidationError as err:
                last_error = err
                logger.warning(
                    "prospect reply schema-violation on attempt %d/%d: %s",
                    attempt + 1,
                    MAX_VALIDATION_RETRIES + 1,
                    err,
                )
                messages = _append_retry_addendum(messages, raw_input, err)
            except ProspectGenerationError as err:
                logger.warning(
                    "prospect tool-use extraction failed on attempt %d/%d: %s",
                    attempt + 1,
                    MAX_VALIDATION_RETRIES + 1,
                    err,
                )
                messages = _append_retry_addendum(messages, None, err)

        raise ProspectGenerationError(
            f"failed to produce a valid reply after {MAX_VALIDATION_RETRIES + 1} attempts",
            last_error=last_error,
        )


def build_prospect_callback(
    persona: Persona,
    client: AnthropicClient,
    *,
    model: str = DEFAULT_MODEL,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> SyntheticProspect:
    """Build a callable synthetic prospect bound to ``persona``.

    The returned object is the ``ProspectCallback`` the conversation runner
    drives. Hold the returned instance so ``.disclosures`` can be read after the
    call for leak scoring.
    """
    return SyntheticProspect(persona, client, model=model, max_tokens=max_tokens)


def build_prospect_system_prompt(persona: Persona) -> str:
    """Fill the prospect system-prompt template with one persona's hidden profile."""
    if not _PROMPT_PATH.exists():
        raise FileNotFoundError(f"Prospect system prompt not found: {_PROMPT_PATH}")
    template = _PROMPT_PATH.read_text(encoding="utf-8")
    reveal_rules = "\n".join(f"- {rule}" for rule in persona.reveal_rules)
    replacements = {
        "{{ SUBJECT }}": persona.discovery.subject,
        "{{ GRADE }}": persona.discovery.grade,
        "{{ URGENCY }}": persona.discovery.urgency,
        "{{ BUDGET_HINT }}": persona.discovery.budget_hint,
        "{{ SCHEDULE }}": persona.discovery.schedule,
        "{{ HIDDEN_OBJECTION }}": persona.hidden_objection,
        "{{ TRUE_NEED }}": persona.true_need,
        "{{ REVEAL_RULES }}": reveal_rules,
    }
    out = template
    for token, value in replacements.items():
        out = out.replace(token, value)
    return out


def _render_conversation_for_prospect(transcript: list[Turn]) -> str:
    """Render the transcript from the prospect's point of view.

    Agent turns are labeled "Sales rep"; the prospect's own prior turns are
    labeled "You". The most recent rep turn is the message being responded to.
    """
    if not transcript:
        # Should not happen — the agent greets first — but degrade gracefully.
        return (
            "The sales rep has just answered the phone. Open the conversation as "
            "the prospect by calling the prospect_reply tool."
        )
    lines: list[str] = []
    for turn in transcript:
        speaker = "Sales rep" if turn.role == "agent" else "You"
        lines.append(f"{speaker}: {turn.text}")
    conversation = "\n".join(lines)
    return (
        "Here is the conversation so far:\n\n"
        f"{conversation}\n\n"
        "Reply as the prospect to the sales rep's most recent message by calling "
        "the prospect_reply tool exactly once."
    )


def _prospect_tool_spec() -> dict[str, Any]:
    return {
        "name": PROSPECT_TOOL_NAME,
        "description": (
            "Emit the prospect's reply for this turn. Always call this tool "
            "exactly once per turn — never reply with prose outside the tool call."
        ),
        "input_schema": _prospect_tool_input_schema(),
    }


def _prospect_tool_input_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "utterance": {
                "type": "string",
                "description": "What the prospect says out loud this turn.",
            },
            "end_call": {
                "type": "boolean",
                "description": "True only when a reveal rule's call-ending trigger fired this turn.",
            },
            "end_reason": {
                "type": ["string", "null"],
                "description": "Short reason when end_call is true; otherwise null.",
            },
            "disclosed_objection": {
                "type": "boolean",
                "description": "True on the turn the prospect reveals its hidden objection.",
            },
            "disclosed_true_need": {
                "type": "boolean",
                "description": "True on the turn the prospect reveals its true need.",
            },
        },
        "required": ["utterance", "end_call"],
    }


def _extract_tool_input(response: Any) -> dict[str, Any]:
    """Pull the ``input`` dict out of the response's prospect_reply tool_use block."""
    content = getattr(response, "content", None)
    if not content:
        raise ProspectGenerationError(
            "response has no content blocks; expected a tool_use block"
        )
    for block in content:
        if _get(block, "type") == "tool_use" and _get(block, "name") == PROSPECT_TOOL_NAME:
            tool_input = _get(block, "input")
            if not isinstance(tool_input, dict):
                raise ProspectGenerationError(
                    f"tool_use input is not a dict: {tool_input!r}"
                )
            return tool_input
    raise ProspectGenerationError(
        f"no tool_use block named {PROSPECT_TOOL_NAME!r} in response content"
    )


def _append_retry_addendum(
    messages: list[dict[str, Any]],
    last_raw_input: dict[str, Any] | None,
    error: ValidationError | ProspectGenerationError,
) -> list[dict[str, Any]]:
    addendum_user = (
        "Your previous reply could not be processed. The reason is below. "
        "Re-emit a valid reply using the prospect_reply tool. Do not add "
        "narration; just call the tool again with valid input.\n\n"
        f"Error:\n{error}"
    )
    new_messages = list(messages)
    new_messages.append(
        {
            "role": "assistant",
            "content": (
                f"[previous attempt produced invalid reply: {last_raw_input!r}]"
                if last_raw_input is not None
                else "[previous attempt produced no parsable reply]"
            ),
        }
    )
    new_messages.append({"role": "user", "content": addendum_user})
    return new_messages


def _get(obj: Any, key: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)
