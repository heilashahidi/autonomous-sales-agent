"""End-to-end smoke: the full two-LLM loop with both LLMs mocked (U7).

Exercises persona -> prospect callback -> real ConversationRunner -> scorer ->
artifacts, asserting on the on-disk output. No real LLM calls (mirrors the
agent's all-mock test convention); the real-LLM smoke is a documented manual
step (see personas/README.md).
"""

from __future__ import annotations

import json
from pathlib import Path

from harness.persona import DiscoveryGroundTruth, Persona
from harness.runner import run_synthetic_call


def _persona() -> Persona:
    return Persona(
        id="e2e_persona",
        archetype="test-prep urgency",
        discovery=DiscoveryGroundTruth(
            subject="math",
            grade="9",
            urgency="this_month",
            budget_hint="flexible",
            schedule="weeknights",
        ),
        hidden_objection="worried tutoring signals the kid is failing",
        true_need="rebuild confidence before the SAT",
        reveal_rules=[
            "Volunteer subject and grade.",
            "End the call if asked for payment before a trial.",
        ],
    )


def _envelope(text, events=None, state_updates=None):
    return {"text": text, "events": events or [], "state_updates": state_updates or {}}


def _reply(utterance, **kw):
    base = {
        "utterance": utterance,
        "end_call": False,
        "end_reason": None,
        "disclosed_objection": False,
        "disclosed_true_need": False,
    }
    base.update(kw)
    return base


def test_full_loop_books_end_to_end(tmp_path, mock_dual_client):
    # A realistic multi-turn discovery-then-book conversation.
    mock_dual_client.queue_agent(
        _envelope("Hi, thanks for calling Nerdy! How can I help?"),
        _envelope(
            "Math for your 9th grader — got it. When are you hoping to start?",
            events=[{"type": "discovery_question_asked", "field": "urgency"}],
            state_updates={"discovery": {"subject": "math", "grade": "9"}},
        ),
        _envelope(
            "This month, weeknights. How does she feel about the material?",
            events=[{"type": "discovery_question_asked", "field": "schedule"}],
            state_updates={
                "discovery": {
                    "urgency": "this_month",
                    "schedule": "weeknights",
                    "budget_hint": "flexible",
                }
            },
        ),
        _envelope(
            "That confidence piece matters. Want to book a trial?",
            events=[{"type": "true_need_reframed", "reframe_summary": "confidence"},
                    {"type": "objection_surfaced", "objection_summary": "stigma"},
                    {"type": "pivot_to_close"}],
            state_updates={"objection_surfaced": True, "true_need_reframed": True},
        ),
        _envelope(
            "Wonderful, you're booked!",
            events=[{"type": "book_trial"}],
            state_updates={"booked": True},
        ),
    )
    mock_dual_client.queue_prospect(
        _reply("Hi, I need math help for my daughter, she's in 9th grade."),
        _reply("This month if we can, weeknights work. Budget's flexible."),
        _reply("Honestly I worry she thinks she's failing.", disclosed_objection=True),
        _reply("Yes, let's book the trial."),
    )

    outcome = run_synthetic_call(
        _persona(),
        tmp_path,
        agent_client=mock_dual_client,
        prospect_client=mock_dual_client,
    )

    assert outcome.call_result.termination_reason == "booked"

    # result.json carries the full field set.
    payload = json.loads((outcome.run_dir / "result.json").read_text())
    for key in (
        "version", "version_full", "persona_id", "termination_reason",
        "final_state", "audit_log", "scores", "error",
    ):
        assert key in payload, f"missing {key} in result.json"
    assert payload["persona_id"] == "e2e_persona"
    assert payload["scores"]["booked"] is True
    assert payload["scores"]["discovery_complete"] is True
    assert payload["scores"]["objection_surfaced"] is True
    assert payload["scores"]["true_need_reframed"] is True
    # Objection disclosed on a later turn, not the first -> no leak.
    assert payload["scores"]["leak_suspected"] is False

    # transcript.jsonl: one Turn per line, contiguous turn indices, agent first.
    lines = (outcome.run_dir / "transcript.jsonl").read_text().splitlines()
    turns = [json.loads(line) for line in lines]
    assert [t["turn_index"] for t in turns] == list(range(len(turns)))
    assert turns[0]["role"] == "agent"
    assert turns[1]["role"] == "prospect"


def test_full_loop_prospect_ends_call_end_to_end(tmp_path, mock_dual_client):
    mock_dual_client.queue_agent(
        _envelope("Hi! Before anything, can I get a credit card on file?"),
    )
    mock_dual_client.queue_prospect(
        _reply(
            "No way, not before a trial. Goodbye.",
            end_call=True,
            end_reason="asked for card before trial",
        ),
    )

    outcome = run_synthetic_call(
        _persona(),
        tmp_path,
        agent_client=mock_dual_client,
        prospect_client=mock_dual_client,
    )

    assert outcome.call_result.termination_reason == "prospect_ended"
    payload = json.loads((outcome.run_dir / "result.json").read_text())
    assert payload["scores"]["booked"] is False
    assert payload["termination_reason"] == "prospect_ended"
