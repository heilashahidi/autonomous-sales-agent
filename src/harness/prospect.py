"""LLM-backed synthetic prospect: a ``ProspectCallback`` for the agent's runner.

The prospect mirrors the agent's structured-output pattern
(``sales_agent.core.turn``): an injected LangChain runnable bound to the
``ProspectReply`` schema via tool-calling, with retry-on-validation-error. The
prospect is seeded with exactly one persona's hidden profile and reveal rules and
plays that person for one call.

The returned object is callable — it satisfies ``ProspectCallback`` — and records,
per prospect turn, whether the hidden objection or true need was disclosed. The
harness runner reads ``.disclosures`` after the call so the scorer can flag a
first-turn realism leak.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from pydantic import BaseModel, ConfigDict, ValidationError

from harness.persona import Persona
from sales_agent.core.turn import Turn

logger = logging.getLogger(__name__)


MAX_VALIDATION_RETRIES = 2

_PROMPT_PATH = Path(__file__).parent / "prompts" / "prospect_system.md"


class ProspectReply(BaseModel):
    """Validated shape of the prospect LLM's per-turn reply."""

    model_config = ConfigDict(extra="forbid")

    utterance: str
    end_call: bool = False
    end_reason: str | None = None
    disclosed_objection: bool = False
    disclosed_true_need: bool = False


# A runnable that maps chat messages to a validated ProspectReply.
ProspectModel = Runnable[list[BaseMessage], ProspectReply]


@dataclass
class ProspectDisclosure:
    """Record of what the prospect disclosed on a single prospect turn."""

    turn_index: int
    disclosed_objection: bool
    disclosed_true_need: bool


class ProspectGenerationError(RuntimeError):
    """Raised when the prospect model cannot produce a valid reply after retries.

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

    def __init__(self, persona: Persona, model: ProspectModel) -> None:
        self.persona = persona
        self.model = model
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
        messages: list[BaseMessage] = [
            SystemMessage(content=self.system_prompt),
            HumanMessage(content=user_message),
        ]
        last_error: ValidationError | None = None

        for attempt in range(MAX_VALIDATION_RETRIES + 1):
            try:
                reply = self.model.invoke(messages)
            except (ValidationError, OutputParserException) as err:
                last_error = err if isinstance(err, ValidationError) else last_error
                logger.warning(
                    "prospect reply failure on attempt %d/%d: %s",
                    attempt + 1,
                    MAX_VALIDATION_RETRIES + 1,
                    err,
                )
                messages = _append_retry_addendum(messages, err)
                continue
            except Exception as call_exc:
                raise ProspectGenerationError(
                    f"model call failed: {type(call_exc).__name__}: {call_exc}"
                ) from call_exc

            if reply is None:
                messages = _append_retry_addendum(messages, "model returned no reply")
                continue
            logger.info("prospect reply validated on attempt %d", attempt + 1)
            return reply

        raise ProspectGenerationError(
            f"failed to produce a valid reply after {MAX_VALIDATION_RETRIES + 1} attempts",
            last_error=last_error,
        )


def build_prospect_callback(persona: Persona, model: ProspectModel) -> SyntheticProspect:
    """Build a callable synthetic prospect bound to ``persona`` and a model runnable.

    Hold the returned instance so ``.disclosures`` can be read after the call for
    leak scoring.
    """
    return SyntheticProspect(persona, model)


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
        return (
            "The sales rep has just answered the phone. Open the conversation as "
            "the prospect."
        )
    lines: list[str] = []
    for turn in transcript:
        speaker = "Sales rep" if turn.role == "agent" else "You"
        lines.append(f"{speaker}: {turn.text}")
    conversation = "\n".join(lines)
    return (
        "Here is the conversation so far:\n\n"
        f"{conversation}\n\n"
        "Reply as the prospect to the sales rep's most recent message."
    )


def _append_retry_addendum(
    messages: list[BaseMessage],
    error: Any,
) -> list[BaseMessage]:
    new_messages = list(messages)
    new_messages.append(
        AIMessage(content="[previous attempt produced an invalid or empty reply]")
    )
    new_messages.append(
        HumanMessage(
            content=(
                "Your previous reply could not be processed. Emit a valid reply. "
                f"Do not add narration.\n\nError:\n{error}"
            )
        )
    )
    return new_messages
