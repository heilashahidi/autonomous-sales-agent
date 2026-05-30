"""Tests for the LLM-backed synthetic prospect callback (U3)."""

from __future__ import annotations

import pytest

from harness.persona import DiscoveryGroundTruth, Persona
from harness.prospect import (
    ProspectGenerationError,
    ProspectReply,
    build_prospect_callback,
    build_prospect_system_prompt,
)
from sales_agent.core.turn import Turn


def _persona() -> Persona:
    return Persona(
        id="p1",
        archetype="test-prep urgency",
        discovery=DiscoveryGroundTruth(
            subject="math",
            grade="9",
            urgency="this_month",
            budget_hint="flexible",
            schedule="weeknight_evenings",
        ),
        hidden_objection="worried tutoring signals the kid is failing",
        true_need="rebuild the student's confidence",
        reveal_rules=[
            "Volunteer subject and grade.",
            "End the call if asked for payment before a trial.",
        ],
    )


def _transcript(*pairs: tuple[str, str]) -> list[Turn]:
    turns: list[Turn] = []
    for idx, (role, text) in enumerate(pairs):
        turns.append(Turn(role=role, text=text, turn_index=idx))
    return turns


# --- schema contract (test-first per execution note) -------------------------


def test_prospect_reply_requires_utterance_and_end_call():
    reply = ProspectReply.model_validate({"utterance": "hi", "end_call": False})
    assert reply.utterance == "hi"
    assert reply.end_call is False
    assert reply.disclosed_objection is False


def test_prospect_reply_rejects_extra_keys():
    with pytest.raises(Exception):
        ProspectReply.model_validate(
            {"utterance": "hi", "end_call": False, "bogus": 1}
        )


# --- callback behavior --------------------------------------------------------


def test_callback_returns_utterance(mock_prospect_client, prospect_reply_factory):
    mock_prospect_client.queue_reply(prospect_reply_factory(utterance="Hi, I need math help."))
    prospect = build_prospect_callback(_persona(), mock_prospect_client)
    out = prospect(_transcript(("agent", "Thanks for calling Nerdy!")))
    assert out == "Hi, I need math help."


def test_end_call_returns_none(mock_prospect_client, prospect_reply_factory):
    mock_prospect_client.queue_reply(
        prospect_reply_factory(
            utterance="I'm not giving my card before a trial. Bye.",
            end_call=True,
            end_reason="asked for card before trial",
        )
    )
    prospect = build_prospect_callback(_persona(), mock_prospect_client)
    out = prospect(_transcript(("agent", "Can I get your card number?")))
    assert out is None


def test_malformed_input_retries_then_raises(mock_prospect_client):
    # Queue three replies all missing the required `utterance` field.
    for _ in range(3):
        mock_prospect_client.queue_raw_block({"end_call": False})
    prospect = build_prospect_callback(_persona(), mock_prospect_client)
    with pytest.raises(ProspectGenerationError):
        prospect(_transcript(("agent", "Hello?")))
    # MAX_VALIDATION_RETRIES + 1 == 3 attempts consumed.
    assert len(mock_prospect_client.messages.calls) == 3


def test_malformed_then_valid_recovers(mock_prospect_client, prospect_reply_factory):
    mock_prospect_client.queue_raw_block({"end_call": False})  # missing utterance
    mock_prospect_client.queue_reply(prospect_reply_factory(utterance="Recovered."))
    prospect = build_prospect_callback(_persona(), mock_prospect_client)
    out = prospect(_transcript(("agent", "Hello?")))
    assert out == "Recovered."
    assert len(mock_prospect_client.messages.calls) == 2


def test_sdk_exception_wrapped(mock_prospect_client):
    mock_prospect_client.queue_raise(RuntimeError("network down"))
    prospect = build_prospect_callback(_persona(), mock_prospect_client)
    with pytest.raises(ProspectGenerationError) as excinfo:
        prospect(_transcript(("agent", "Hello?")))
    assert "Prospect LLM" in str(excinfo.value)
    assert "network down" in str(excinfo.value)


def test_latest_agent_turn_is_in_prompt(mock_prospect_client, prospect_reply_factory):
    mock_prospect_client.queue_reply(prospect_reply_factory())
    prospect = build_prospect_callback(_persona(), mock_prospect_client)
    prospect(_transcript(("agent", "What grade is your son in?")))
    sent = mock_prospect_client.messages.calls[0]
    user_msg = sent["messages"][0]["content"]
    assert "What grade is your son in?" in user_msg
    assert "Sales rep:" in user_msg


def test_disclosures_recorded_per_turn(mock_prospect_client, prospect_reply_factory):
    mock_prospect_client.queue_replies(
        [
            prospect_reply_factory(utterance="Hi, math help."),
            prospect_reply_factory(
                utterance="Honestly I worry he's failing.",
                disclosed_objection=True,
            ),
        ]
    )
    prospect = build_prospect_callback(_persona(), mock_prospect_client)
    # First prospect turn: transcript has only the greeting (turn_index 1).
    prospect(_transcript(("agent", "Thanks for calling!")))
    # Second prospect turn: transcript has greeting + p1 + agent (turn_index 3).
    prospect(
        _transcript(
            ("agent", "Thanks for calling!"),
            ("prospect", "Hi, math help."),
            ("agent", "How does he feel about it?"),
        )
    )
    assert len(prospect.disclosures) == 2
    assert prospect.disclosures[0].turn_index == 1
    assert prospect.disclosures[0].disclosed_objection is False
    assert prospect.disclosures[1].turn_index == 3
    assert prospect.disclosures[1].disclosed_objection is True


def test_system_prompt_injects_persona_fields():
    prompt = build_prospect_system_prompt(_persona())
    assert "math" in prompt
    assert "worried tutoring signals the kid is failing" in prompt
    assert "rebuild the student's confidence" in prompt
    assert "End the call if asked for payment before a trial." in prompt
    # No unfilled placeholders remain.
    assert "{{" not in prompt


def test_callback_does_not_mutate_transcript(mock_prospect_client, prospect_reply_factory):
    mock_prospect_client.queue_reply(prospect_reply_factory())
    prospect = build_prospect_callback(_persona(), mock_prospect_client)
    transcript = _transcript(("agent", "Hi"))
    before = list(transcript)
    prospect(transcript)
    assert transcript == before  # unchanged length and contents
