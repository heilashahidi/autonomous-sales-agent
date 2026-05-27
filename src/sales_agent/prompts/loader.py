"""Assemble the v0 system prompt by inlining the KB at the placeholder."""

from __future__ import annotations

from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent
_KB_DIR = _PROMPTS_DIR.parent / "kb"

_TEMPLATE_PATH = _PROMPTS_DIR / "v0_system.md"
_KB_PATH = _KB_DIR / "k12_tutoring.md"

KB_PLACEHOLDER = "{{ KB_CONTENT }}"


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

    return template.replace(KB_PLACEHOLDER, kb.strip())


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
