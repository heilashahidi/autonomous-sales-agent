"""Tests for harness run orchestration and artifacts (U5)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from harness.persona import DiscoveryGroundTruth, Persona
from harness.runner import _resolve_max_turns, run_synthetic_call


def _persona(max_turns: int | None = None) -> Persona:
    return Persona(
        id="p1",
        archetype="test-prep urgency",
        discovery=DiscoveryGroundTruth(
            subject="math",
            grade="9",
            urgency="this_month",
            budget_hint="flexible",
            schedule="weeknights",
        ),
        hidden_objection="stigma worry",
        true_need="confidence",
        reveal_rules=["Volunteer subject."],
        max_turns=max_turns,
    )


def _queue_booking_conversation(agent_client, prospect_client, envelope_factory, prospect_reply_factory):
    # Greeting (non-terminal).
    agent_client.queue_envelope(envelope_factory(text="Hi, thanks for calling Nerdy!"))
    # Prospect opener.
    prospect_client.queue_reply(prospect_reply_factory(utterance="Hi, I need math help."))
    # Agent captures all discovery + flags.
    agent_client.queue_envelope(
        envelope_factory(
            text="Got it — let me ask a few things.",
            events=[{"type": "pivot_to_close"}],
            state_updates={
                "discovery": {
                    "subject": "math",
                    "grade": "9",
                    "urgency": "this_month",
                    "budget_hint": "flexible",
                    "schedule": "weeknights",
                },
                "objection_surfaced": True,
                "true_need_reframed": True,
            },
        )
    )
    # Prospect agrees.
    prospect_client.queue_reply(prospect_reply_factory(utterance="Yes, let's book it."))
    # Agent books (terminal).
    agent_client.queue_envelope(
        envelope_factory(
            text="Booked!",
            events=[{"type": "book_trial"}],
            state_updates={"booked": True},
        )
    )


def test_happy_path_books_and_writes_artifacts(
    tmp_path, mock_anthropic_client, mock_prospect_client, envelope_factory, prospect_reply_factory
):
    _queue_booking_conversation(
        mock_anthropic_client, mock_prospect_client, envelope_factory, prospect_reply_factory
    )
    outcome = run_synthetic_call(
        _persona(),
        tmp_path,
        agent_client=mock_anthropic_client,
        prospect_client=mock_prospect_client,
    )
    assert outcome.call_result.termination_reason == "booked"
    assert outcome.scorecard.booked is True
    assert outcome.scorecard.discovery_complete is True

    # Three artifacts exist.
    assert (outcome.run_dir / "transcript.jsonl").exists()
    assert (outcome.run_dir / "result.json").exists()
    assert (outcome.run_dir / "version.txt").exists()

    payload = json.loads((outcome.run_dir / "result.json").read_text())
    assert payload["persona_id"] == "p1"
    assert payload["version"] == outcome.version
    assert payload["version_full"] == outcome.version_full
    assert payload["scores"]["booked"] is True
    assert payload["scores"] == outcome.scorecard.model_dump()
    assert payload["termination_reason"] == "booked"


def test_run_dir_name_contains_version_and_persona(
    tmp_path, mock_anthropic_client, mock_prospect_client, envelope_factory, prospect_reply_factory
):
    _queue_booking_conversation(
        mock_anthropic_client, mock_prospect_client, envelope_factory, prospect_reply_factory
    )
    outcome = run_synthetic_call(
        _persona(),
        tmp_path,
        agent_client=mock_anthropic_client,
        prospect_client=mock_prospect_client,
    )
    name = outcome.run_dir.name
    assert outcome.version in name
    assert "p1" in name


def test_transcript_is_one_turn_per_line(
    tmp_path, mock_anthropic_client, mock_prospect_client, envelope_factory, prospect_reply_factory
):
    _queue_booking_conversation(
        mock_anthropic_client, mock_prospect_client, envelope_factory, prospect_reply_factory
    )
    outcome = run_synthetic_call(
        _persona(),
        tmp_path,
        agent_client=mock_anthropic_client,
        prospect_client=mock_prospect_client,
    )
    lines = (outcome.run_dir / "transcript.jsonl").read_text().splitlines()
    parsed = [json.loads(line) for line in lines]
    assert [t["turn_index"] for t in parsed] == list(range(len(parsed)))
    assert parsed[0]["role"] == "agent"  # greeting first


def test_ae1_prospect_ends_call_on_disqualifier(
    tmp_path, mock_anthropic_client, mock_prospect_client, envelope_factory, prospect_reply_factory
):
    # Agent greeting, then prospect ends the call (reveal-rule disqualifier).
    mock_anthropic_client.queue_envelope(envelope_factory(text="Can I get your card first?"))
    mock_prospect_client.queue_reply(
        prospect_reply_factory(
            utterance="No — I'm not giving my card before a trial. Goodbye.",
            end_call=True,
            end_reason="asked for card before trial",
        )
    )
    outcome = run_synthetic_call(
        _persona(),
        tmp_path,
        agent_client=mock_anthropic_client,
        prospect_client=mock_prospect_client,
    )
    assert outcome.call_result.termination_reason == "prospect_ended"
    assert outcome.scorecard.booked is False
    # Full artifact set still written.
    assert (outcome.run_dir / "result.json").exists()


def test_prospect_failure_records_agent_error(
    tmp_path, mock_anthropic_client, mock_prospect_client, envelope_factory
):
    # Greeting succeeds, then the prospect LLM call fails.
    mock_anthropic_client.queue_envelope(envelope_factory(text="Hi!"))
    mock_prospect_client.queue_raise(RuntimeError("prospect network down"))
    outcome = run_synthetic_call(
        _persona(),
        tmp_path,
        agent_client=mock_anthropic_client,
        prospect_client=mock_prospect_client,
    )
    assert outcome.call_result.termination_reason == "agent_error"
    assert outcome.call_result.error is not None
    assert "Prospect LLM" in outcome.call_result.error
    # Partial artifacts written, not a crash.
    assert (outcome.run_dir / "result.json").exists()


def test_two_versions_produce_distinct_dirs(
    tmp_path, monkeypatch, mock_anthropic_client, mock_prospect_client, envelope_factory, prospect_reply_factory
):
    # Origin AE3 / R10 / R11: two agent versions -> two distinct run dirs.
    def run_once(version_full: str) -> Path:
        monkeypatch.setattr(
            "harness.runner.compute_agent_version",
            lambda full=False: version_full if full else version_full[:12],
        )
        _queue_booking_conversation(
            mock_anthropic_client, mock_prospect_client, envelope_factory, prospect_reply_factory
        )
        return run_synthetic_call(
            _persona(),
            tmp_path,
            agent_client=mock_anthropic_client,
            prospect_client=mock_prospect_client,
        ).run_dir

    dir_a = run_once("a" * 64)
    dir_b = run_once("b" * 64)
    assert dir_a != dir_b
    assert dir_a.exists() and dir_b.exists()
    assert "aaaaaaaaaaaa" in dir_a.name
    assert "bbbbbbbbbbbb" in dir_b.name


def test_resolve_max_turns_precedence():
    # Explicit overrides persona, which overrides default.
    assert _resolve_max_turns(7, _persona(max_turns=20)) == 7
    assert _resolve_max_turns(None, _persona(max_turns=20)) == 20
    assert _resolve_max_turns(None, _persona(max_turns=None)) == 40


def test_max_turns_override_threaded_to_runner(
    tmp_path, mock_anthropic_client, mock_prospect_client, envelope_factory
):
    # max_turns=1: after the greeting (turn 0), next_turn_index=1 >= 1 -> max_turns.
    mock_anthropic_client.queue_envelope(envelope_factory(text="Hi!"))
    outcome = run_synthetic_call(
        _persona(),
        tmp_path,
        agent_client=mock_anthropic_client,
        prospect_client=mock_prospect_client,
        max_turns=1,
    )
    assert outcome.call_result.termination_reason == "max_turns"
    # The prospect was never asked to speak.
    assert outcome.scorecard.leak_suspected is False
