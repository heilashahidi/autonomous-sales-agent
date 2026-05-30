"""Persona schema and library loader.

A persona is a hand-crafted synthetic-prospect profile: the ground-truth
discovery facts the prospect will give when asked, exactly one hidden objection,
exactly one true need beneath the stated need, and natural-language reveal rules
the prospect LLM follows during a call. The schema is closed (``extra='forbid'``)
so an authoring typo (e.g. ``objections`` for ``objection``) raises a
``ValidationError`` instead of silently producing an untracked field — same
discipline the agent's state contract uses (``sales_agent.contracts.state``).
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

# The checked-in persona library lives at the repo root, a sibling of ``src/``.
# Resolve it relative to this file so the default works regardless of cwd.
_DEFAULT_PERSONAS_DIR = Path(__file__).resolve().parents[2] / "personas"


class DiscoveryGroundTruth(BaseModel):
    """The five discovery facts a persona will disclose when the agent asks.

    These mirror ``sales_agent.contracts.state.DiscoveryFields`` but every field
    is required: a persona must have a concrete answer to each discovery
    question so the scorer has a ground truth to check capture against.
    """

    model_config = ConfigDict(extra="forbid")

    subject: str
    grade: str
    urgency: str
    budget_hint: str
    schedule: str


class Persona(BaseModel):
    """A single hand-crafted synthetic prospect.

    ``hidden_objection`` and ``true_need`` are single strings by design (origin
    R2: exactly one of each). A list type would invite authoring two objections
    into one persona, which v0's deterministic single-objection scoring cannot
    represent.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    archetype: str
    discovery: DiscoveryGroundTruth
    hidden_objection: str
    true_need: str
    reveal_rules: list[str] = Field(min_length=1)
    # A turn cap of 0 or negative is meaningless and would make ConversationRunner
    # raise mid-run; reject it at load time with a clear PersonaError instead.
    max_turns: int | None = Field(default=None, gt=0)
    notes: str | None = None


class PersonaError(Exception):
    """Raised when a persona cannot be found or fails to load/validate."""


def _personas_dir(personas_dir: Path | None) -> Path:
    return personas_dir if personas_dir is not None else _DEFAULT_PERSONAS_DIR


def load_persona(persona_id: str, personas_dir: Path | None = None) -> Persona:
    """Load and validate a single persona by ID.

    Args:
        persona_id: The persona's ``id`` (also its filename stem).
        personas_dir: Directory to read from; defaults to the repo ``personas/``.

    Raises:
        PersonaError: when the file is missing or fails schema validation.
    """
    directory = _personas_dir(personas_dir)
    path = directory / f"{persona_id}.json"
    if not path.exists():
        available = ", ".join(list_personas(directory)) or "(none found)"
        raise PersonaError(
            f"Persona {persona_id!r} not found in {directory}. Available: {available}"
        )
    return _load_persona_file(path)


def list_personas(personas_dir: Path | None = None) -> list[str]:
    """Return the sorted IDs (filename stems) of every persona JSON in the dir.

    Returns an empty list when the directory does not exist — callers that need
    a non-empty library should check the result.
    """
    directory = _personas_dir(personas_dir)
    if not directory.exists():
        return []
    return sorted(p.stem for p in directory.glob("*.json"))


def load_all_personas(personas_dir: Path | None = None) -> list[Persona]:
    """Load and validate every persona in the directory.

    Raises:
        PersonaError: on the first persona that fails to load/validate.
    """
    directory = _personas_dir(personas_dir)
    return [load_persona(pid, directory) for pid in list_personas(directory)]


def _load_persona_file(path: Path) -> Persona:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PersonaError(f"{path}: invalid JSON: {exc}") from exc
    try:
        persona = Persona.model_validate(raw)
    except ValidationError as exc:
        raise PersonaError(f"{path}: persona failed schema validation: {exc}") from exc
    if persona.id != path.stem:
        raise PersonaError(
            f"{path}: persona id {persona.id!r} does not match filename stem {path.stem!r}"
        )
    return persona
