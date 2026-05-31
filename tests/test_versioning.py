"""Tests for the agent-version content hash."""

from __future__ import annotations

import re

from sales_agent.versioning import (
    HASH_TRUNCATION,
    compute_agent_version,
    compute_agent_version_full,
    compute_version_from_text,
)


class TestComputeAgentVersion:
    def test_returns_twelve_char_hex_string(self) -> None:
        version = compute_agent_version()
        assert isinstance(version, str)
        assert len(version) == HASH_TRUNCATION == 12
        assert re.fullmatch(r"[0-9a-f]{12}", version), (
            f"expected 12-char hex, got {version!r}"
        )

    def test_deterministic_across_repeated_calls(self) -> None:
        assert compute_agent_version() == compute_agent_version()

    def test_full_hash_is_64_chars(self) -> None:
        full = compute_agent_version_full()
        assert len(full) == 64
        assert re.fullmatch(r"[0-9a-f]{64}", full)

    def test_truncated_is_prefix_of_full(self) -> None:
        assert compute_agent_version_full().startswith(compute_agent_version())


class TestComputeVersionFromText:
    def test_different_content_produces_different_hash(self) -> None:
        a = compute_version_from_text("template A", "kb A")
        b = compute_version_from_text("template B", "kb B")
        assert a != b

    def test_trailing_whitespace_on_lines_does_not_change_hash(self) -> None:
        a = compute_version_from_text("hello\nworld\n", "kb\n")
        b = compute_version_from_text("hello   \nworld   \n", "kb   \n")
        assert a == b, "trailing whitespace per line should not churn the hash"

    def test_extra_trailing_newlines_do_not_change_hash(self) -> None:
        a = compute_version_from_text("hello\nworld\n", "kb\n")
        b = compute_version_from_text("hello\nworld\n\n\n\n", "kb\n\n\n")
        assert a == b, "extra trailing newlines should not churn the hash"

    def test_collapsing_blank_line_runs_does_not_change_hash(self) -> None:
        a = compute_version_from_text("alpha\n\nbeta\n", "kb\n")
        b = compute_version_from_text("alpha\n\n\n\nbeta\n", "kb\n")
        assert a == b, "multiple blank lines should collapse to one"

    def test_adding_a_paragraph_break_is_substantive(self) -> None:
        """Going from zero blank lines to one IS a real edit — different paragraph structure."""
        a = compute_version_from_text("alpha\nbeta\n", "kb\n")
        b = compute_version_from_text("alpha\n\nbeta\n", "kb\n")
        assert a != b

    def test_substantive_content_change_in_kb_changes_hash(self) -> None:
        a = compute_version_from_text("template\n", "alpha\n")
        b = compute_version_from_text("template\n", "alpha beta\n")
        assert a != b

    def test_substantive_content_change_in_template_changes_hash(self) -> None:
        a = compute_version_from_text("alpha\n", "kb\n")
        b = compute_version_from_text("alpha beta\n", "kb\n")
        assert a != b

    def test_template_and_kb_not_interchangeable(self) -> None:
        """Different bundles produce different hashes even when bytes happen to match."""
        a = compute_version_from_text("X", "Y")
        b = compute_version_from_text("Y", "X")
        assert a != b

    def test_playbook_change_churns_hash(self) -> None:
        # Editing the methodology must change the agent version so the harness can A/B it.
        a = compute_version_from_text("template\n", "kb\n", "play A\n")
        b = compute_version_from_text("template\n", "kb\n", "play B\n")
        assert a != b

    def test_adding_playbook_changes_hash(self) -> None:
        # Same template+kb, with vs without a playbook layer, are different agents.
        without = compute_version_from_text("template\n", "kb\n")
        with_pb = compute_version_from_text("template\n", "kb\n", "methodology\n")
        assert without != with_pb

    def test_playbook_not_interchangeable_with_kb(self) -> None:
        a = compute_version_from_text("t\n", "kb\n", "pb\n")
        b = compute_version_from_text("t\n", "pb\n", "kb\n")
        assert a != b


class TestMissingSourceFiles:
    """R7: compute_agent_version must surface a clear error when source files are missing."""

    def test_missing_template_file_raises_file_not_found(
        self, monkeypatch, tmp_path
    ) -> None:
        import pytest

        from sales_agent.prompts import loader

        kb_file = tmp_path / "kb.md"
        kb_file.write_text("kb content\n", encoding="utf-8")

        monkeypatch.setattr(
            loader, "_TEMPLATE_PATH", tmp_path / "does_not_exist.md"
        )
        monkeypatch.setattr(loader, "_KB_PATH", kb_file)

        with pytest.raises(FileNotFoundError):
            compute_agent_version()

    def test_missing_kb_file_raises_file_not_found(
        self, monkeypatch, tmp_path
    ) -> None:
        import pytest

        from sales_agent.prompts import loader

        template = tmp_path / "template.md"
        template.write_text("hello\n{{ KB_CONTENT }}\n", encoding="utf-8")

        monkeypatch.setattr(loader, "_TEMPLATE_PATH", template)
        monkeypatch.setattr(loader, "_KB_PATH", tmp_path / "missing_kb.md")

        with pytest.raises(FileNotFoundError):
            compute_agent_version()
