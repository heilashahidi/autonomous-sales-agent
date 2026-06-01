"""Tests for the system-prompt loader."""

from __future__ import annotations

import pytest

from sales_agent.prompts.loader import (
    KB_PLACEHOLDER,
    PLAYBOOK_PLACEHOLDER,
    normalize,
    assemble_system_prompt,
    normalized_bundle,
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
        assert "Hallie" in prompt

    def test_playbook_placeholder_is_replaced(self) -> None:
        prompt = assemble_system_prompt()
        assert PLAYBOOK_PLACEHOLDER not in prompt

    def test_playbook_content_is_inlined(self) -> None:
        prompt = assemble_system_prompt()
        # A canonical heading from sales_methodology.md should appear inlined.
        assert "Sales methodology" in prompt
        assert "Handle objections by exploring, not rebutting" in prompt

    def test_playbook_placeholder_optional_when_absent(self, monkeypatch, tmp_path) -> None:
        # A template without the playbook placeholder still assembles (no playbook needed).
        from sales_agent.prompts import loader

        template = tmp_path / "t.md"
        template.write_text("hi\n{{ KB_CONTENT }}\nbye\n", encoding="utf-8")
        kb = tmp_path / "kb.md"
        kb.write_text("facts\n", encoding="utf-8")
        monkeypatch.setattr(loader, "_TEMPLATE_PATH", template)
        monkeypatch.setattr(loader, "_KB_PATH", kb)
        out = loader.assemble_system_prompt()
        assert "facts" in out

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


class TestNormalizedBundle:
    def test_returns_three_nonempty_strings(self) -> None:
        template, kb, playbook = normalized_bundle()
        assert all(isinstance(x, str) for x in (template, kb, playbook))
        assert len(template) > 0 and len(kb) > 0
        # The real repo has a playbook file, so its component is populated.
        assert len(playbook) > 0

    def test_playbook_empty_when_file_missing(self, monkeypatch, tmp_path) -> None:
        from sales_agent.prompts import loader

        monkeypatch.setattr(loader, "_PLAYBOOK_PATH", tmp_path / "no_playbook.md")
        _, _, playbook = loader.normalized_bundle()
        assert playbook == ""


class TestAssemblerErrorPaths:
    """R5: surface clear errors when source files are missing or malformed."""

    def test_missing_placeholder_raises_value_error(self, monkeypatch, tmp_path) -> None:
        from sales_agent.prompts import loader

        bad_template = tmp_path / "bad_template.md"
        bad_template.write_text("system prompt with no placeholder\n", encoding="utf-8")
        kb_file = tmp_path / "kb.md"
        kb_file.write_text("kb content\n", encoding="utf-8")

        monkeypatch.setattr(loader, "_TEMPLATE_PATH", bad_template)
        monkeypatch.setattr(loader, "_KB_PATH", kb_file)

        with pytest.raises(ValueError, match="placeholder"):
            loader.assemble_system_prompt()

    def test_missing_template_file_raises_file_not_found(
        self, monkeypatch, tmp_path
    ) -> None:
        from sales_agent.prompts import loader

        kb_file = tmp_path / "kb.md"
        kb_file.write_text("kb content\n", encoding="utf-8")

        monkeypatch.setattr(
            loader, "_TEMPLATE_PATH", tmp_path / "does_not_exist.md"
        )
        monkeypatch.setattr(loader, "_KB_PATH", kb_file)

        with pytest.raises(FileNotFoundError):
            loader.assemble_system_prompt()

    def test_missing_kb_file_raises_file_not_found(
        self, monkeypatch, tmp_path
    ) -> None:
        from sales_agent.prompts import loader

        template = tmp_path / "template.md"
        template.write_text("prefix\n{{ KB_CONTENT }}\nsuffix\n", encoding="utf-8")

        monkeypatch.setattr(loader, "_TEMPLATE_PATH", template)
        monkeypatch.setattr(loader, "_KB_PATH", tmp_path / "missing_kb.md")

        with pytest.raises(FileNotFoundError):
            loader.assemble_system_prompt()


class TestNormalize:
    def test_strips_trailing_whitespace_per_line(self) -> None:
        assert normalize("hello   \nworld   \n") == "hello\nworld\n"

    def test_collapses_runs_of_blank_lines(self) -> None:
        assert normalize("a\n\n\n\nb\n") == "a\n\nb\n"

    def test_ensures_single_trailing_newline(self) -> None:
        assert normalize("a\nb") == "a\nb\n"
        assert normalize("a\nb\n\n\n") == "a\nb\n"

    def test_whitespace_only_changenormalizes_to_same(self) -> None:
        a = normalize("section one\n\nsection two\n")
        b = normalize("section one  \n   \n\n\nsection two\n\n\n")
        assert a == b
