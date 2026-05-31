"""Assemble the v0 system prompt by inlining the KB at the placeholder."""

from __future__ import annotations

from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent
_KB_DIR = _PROMPTS_DIR.parent / "kb"
_PLAYBOOK_DIR = _PROMPTS_DIR.parent / "playbook"

_TEMPLATE_PATH = _PROMPTS_DIR / "v0_system.md"
_KB_PATH = _KB_DIR / "k12_tutoring.md"
_PLAYBOOK_PATH = _PLAYBOOK_DIR / "sales_methodology.md"

KB_PLACEHOLDER = "{{ KB_CONTENT }}"
PLAYBOOK_PLACEHOLDER = "{{ PLAYBOOK_CONTENT }}"


def assemble_system_prompt() -> str:
    """Read the system prompt template and KB, inline the KB at the placeholder.

    Raises:
        FileNotFoundError: when either source file is missing.
        ValueError: when the template does not contain the KB placeholder.
    """
    if not _TEMPLATE_PATH.exists():
        raise FileNotFoundError(
            f"System prompt template not found: {_TEMPLATE_PATH}"
        )
    if not _KB_PATH.exists():
        raise FileNotFoundError(f"Knowledge base file not found: {_KB_PATH}")

    template = _TEMPLATE_PATH.read_text(encoding="utf-8")
    kb = _KB_PATH.read_text(encoding="utf-8")

    if KB_PLACEHOLDER not in template:
        raise ValueError(
            f"System prompt template missing required placeholder: {KB_PLACEHOLDER!r}"
        )

    assembled = template.replace(KB_PLACEHOLDER, kb.strip())

    # The playbook (behavioral sales methodology) is inlined only when the
    # template opts in via the placeholder. Optional so that custom/minimal
    # templates (e.g. in tests) need not carry it.
    if PLAYBOOK_PLACEHOLDER in template:
        if not _PLAYBOOK_PATH.exists():
            raise FileNotFoundError(f"Playbook file not found: {_PLAYBOOK_PATH}")
        playbook = _PLAYBOOK_PATH.read_text(encoding="utf-8")
        assembled = assembled.replace(PLAYBOOK_PLACEHOLDER, playbook.strip())

    return assembled


def normalized_prompt_and_kb() -> tuple[str, str]:
    """Return the (template, KB) pair with whitespace normalized for content hashing.

    Normalization: strip trailing whitespace on each line, collapse runs of blank
    lines to a single blank line, ensure exactly one trailing newline. This lets
    cosmetic edits (extra blank lines, trailing spaces) leave the agent-version
    hash unchanged while substantive edits churn it.
    """
    template = normalize(_TEMPLATE_PATH.read_text(encoding="utf-8"))
    kb = normalize(_KB_PATH.read_text(encoding="utf-8"))
    return template, kb


def normalized_bundle() -> tuple[str, str, str]:
    """Return the normalized (template, KB, playbook) triple for content hashing.

    The playbook is part of the agent's behavior surface, so it must be part of
    the version hash — otherwise editing the methodology would not churn the
    agent version and the evaluation harness could not A/B it. When no playbook
    file exists, its component is the empty string (the agent simply has no
    methodology layer at that version).
    """
    template, kb = normalized_prompt_and_kb()
    playbook = (
        normalize(_PLAYBOOK_PATH.read_text(encoding="utf-8"))
        if _PLAYBOOK_PATH.exists()
        else ""
    )
    return template, kb, playbook


def normalize(text: str) -> str:
    """Whitespace-normalize text for stable content hashing.

    Strips trailing whitespace per line, collapses runs of blank lines to one,
    and ensures exactly one trailing newline.
    """
    lines = [line.rstrip() for line in text.splitlines()]
    out: list[str] = []
    blank = False
    for line in lines:
        if line == "":
            if blank:
                continue
            blank = True
        else:
            blank = False
        out.append(line)
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out) + "\n"
