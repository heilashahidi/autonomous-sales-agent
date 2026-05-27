"""Tests for the system-prompt loader."""

from __future__ import annotations

from sales_agent.prompts.loader import (
    KB_PLACEHOLDER,
    _normalize,
    assemble_system_prompt,
    normalized_prompt_and_kb,
)


class TestAssembleSystemPrompt:
    def test_returns_non_empty_string(self) -> None:
        prompt = assemble_system_prompt()
        assert isinstance(prompt, str)
        assert len(prompt) > 0

    def test_kb_placeholder_is_replaced(self) -> None:
        prompt = assemble_system_prompt()
        assert KB_PLACEHOLDER not in prompt

    def test_kb_content_is_inlined(self) -> None:
        prompt = assemble_system_prompt()
        # A canonical chunk heading from k12_tutoring.md should appear in the assembled prompt.
        assert "Common objection: \"I'm worried my child is falling behind\"" in prompt
        assert "When to escalate" in prompt

    def test_all_six_event_types_present(self) -> None:
        prompt = assemble_system_prompt()
        for event_type in (
            "discovery_question_asked",
            "objection_surfaced",
            "true_need_reframed",
            "pivot_to_close",
            "book_trial",
            "escalate",
        ):
            assert event_type in prompt, f"event type {event_type!r} missing"

    def test_all_four_escalation_trigger_classes_present(self) -> None:
        prompt = assemble_system_prompt()
        # The prompt names the four escalation cases; presence of each phrase confirms it.
        assert "discount" in prompt
        assert "refund" in prompt or "cancel" in prompt
        assert "complaint" in prompt
        assert "knowledge base cannot answer" in prompt

    def test_persona_name_present(self) -> None:
        prompt = assemble_system_prompt()
        assert "Alex" in prompt

    def test_assembled_prompt_under_context_window(self) -> None:
        # A coarse upper bound. Claude Sonnet 4.6's input context is well over 100k tokens
        # but the v0 prompt should be comfortably under 50k characters.
        prompt = assemble_system_prompt()
        assert len(prompt) < 50_000, (
            f"Assembled prompt is {len(prompt)} chars — KB+template should stay well under"
        )


class TestNormalizedPromptAndKB:
    def test_returns_two_strings(self) -> None:
        template, kb = normalized_prompt_and_kb()
        assert isinstance(template, str)
        assert isinstance(kb, str)
        assert len(template) > 0
        assert len(kb) > 0

    def test_idempotent(self) -> None:
        template1, kb1 = normalized_prompt_and_kb()
        template2, kb2 = normalized_prompt_and_kb()
        assert template1 == template2
        assert kb1 == kb2


class TestNormalize:
    def test_strips_trailing_whitespace_per_line(self) -> None:
        assert _normalize("hello   \nworld   \n") == "hello\nworld\n"

    def test_collapses_runs_of_blank_lines(self) -> None:
        assert _normalize("a\n\n\n\nb\n") == "a\n\nb\n"

    def test_ensures_single_trailing_newline(self) -> None:
        assert _normalize("a\nb") == "a\nb\n"
        assert _normalize("a\nb\n\n\n") == "a\nb\n"

    def test_whitespace_only_change_normalizes_to_same(self) -> None:
        a = _normalize("section one\n\nsection two\n")
        b = _normalize("section one  \n   \n\n\nsection two\n\n\n")
        assert a == b
