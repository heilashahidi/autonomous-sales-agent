"""Agent version: a content hash of the (normalized prompt + normalized KB) bundle.

Scope (per doc-review ADV-2 finding):

The hash identifies the prompt+KB pair ONLY. Holding the LLM model identifier,
the envelope schema code, and the prompt-assembly logic fixed is the caller's
responsibility — pinned via SDK version in ``pyproject.toml`` and Python source
via git. When any of those change, a code-level commit invalidates the agent's
behavior even though the content hash is unchanged. The CLI records the full
git HEAD alongside the content version so reviewers can correlate.
"""

from __future__ import annotations

import hashlib

from sales_agent.prompts.loader import normalize, normalized_bundle


HASH_TRUNCATION = 12


def compute_agent_version(full: bool = False) -> str:
    """Return the SHA256 over the normalized prompt + KB + playbook bundle.

    Pass ``full=True`` for the 64-char hex digest; default returns the
    12-char prefix.
    """
    template, kb, playbook = normalized_bundle()
    digest = _hash(template, kb, playbook)
    return digest if full else digest[:HASH_TRUNCATION]


def compute_agent_version_full() -> str:
    """Return the full 64-char SHA256 hex digest. Alias for ``compute_agent_version(full=True)``."""
    return compute_agent_version(full=True)


def compute_version_from_text(
    template_text: str, kb_text: str, playbook_text: str = ""
) -> str:
    """Compute the truncated version from explicit text — primarily for tests.

    Applies the same normalization rule as ``compute_agent_version`` so cosmetic
    edits (extra blank lines, trailing whitespace) leave the hash stable. The
    ``playbook_text`` component defaults to empty for callers that predate the
    methodology layer.
    """
    template = normalize(template_text)
    kb = normalize(kb_text)
    playbook = normalize(playbook_text) if playbook_text else ""
    return _hash(template, kb, playbook)[:HASH_TRUNCATION]


def _hash(template: str, kb: str, playbook: str = "") -> str:
    full = (template + "\n---\n" + kb + "\n---\n" + playbook).encode("utf-8")
    return hashlib.sha256(full).hexdigest()
