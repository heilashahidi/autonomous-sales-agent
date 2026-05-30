"""Tests for the persona schema and library loader (U1) and the checked-in
persona library coverage (U2)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from harness.persona import (
    DiscoveryGroundTruth,
    Persona,
    PersonaError,
    list_personas,
    load_all_personas,
    load_persona,
)

# The real checked-in library, used by the U2 coverage tests.
_REPO_PERSONAS_DIR = Path(__file__).resolve().parents[2] / "personas"


def _valid_persona_dict(persona_id: str = "sample") -> dict:
    return {
        "id": persona_id,
        "archetype": "test-prep urgency",
        "discovery": {
            "subject": "math",
            "grade": "9",
            "urgency": "this_month",
            "budget_hint": "flexible",
            "schedule": "weeknight_evenings",
        },
        "hidden_objection": "worried tutoring signals the kid is failing",
        "true_need": "rebuild the student's confidence before the SAT",
        "reveal_rules": [
            "Volunteer the subject and grade up front.",
            "Only mention the confidence concern if asked an emotional question.",
        ],
    }


def _write_persona(directory: Path, data: dict) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{data['id']}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# --- U1: schema ---------------------------------------------------------------


def test_valid_persona_loads_all_fields():
    persona = Persona.model_validate(_valid_persona_dict())
    assert persona.id == "sample"
    assert isinstance(persona.discovery, DiscoveryGroundTruth)
    assert persona.discovery.subject == "math"
    assert persona.hidden_objection
    assert persona.true_need
    assert persona.reveal_rules
    assert persona.max_turns is None


def test_missing_required_field_raises():
    data = _valid_persona_dict()
    del data["hidden_objection"]
    with pytest.raises(ValidationError):
        Persona.model_validate(data)


def test_extra_key_raises_closed_schema():
    data = _valid_persona_dict()
    data["objections"] = ["typo of hidden_objection"]
    with pytest.raises(ValidationError):
        Persona.model_validate(data)


def test_discovery_extra_key_raises():
    data = _valid_persona_dict()
    data["discovery"]["grade_level"] = "9"  # near-synonym typo for `grade`
    with pytest.raises(ValidationError):
        Persona.model_validate(data)


def test_empty_reveal_rules_raises():
    data = _valid_persona_dict()
    data["reveal_rules"] = []
    with pytest.raises(ValidationError):
        Persona.model_validate(data)


def test_nonpositive_max_turns_raises():
    # A 0/negative turn cap is rejected at load, not deferred to a mid-run crash.
    for bad in (0, -1):
        data = _valid_persona_dict()
        data["max_turns"] = bad
        with pytest.raises(ValidationError):
            Persona.model_validate(data)


def test_hidden_objection_is_single_string_not_list():
    data = _valid_persona_dict()
    data["hidden_objection"] = ["a", "b"]
    with pytest.raises(ValidationError):
        Persona.model_validate(data)


# --- U1: loader ---------------------------------------------------------------


def test_load_persona_round_trip(tmp_path: Path):
    _write_persona(tmp_path, _valid_persona_dict("alpha"))
    persona = load_persona("alpha", tmp_path)
    assert persona.id == "alpha"


def test_load_unknown_persona_raises_with_id_and_dir(tmp_path: Path):
    _write_persona(tmp_path, _valid_persona_dict("alpha"))
    with pytest.raises(PersonaError) as excinfo:
        load_persona("nonexistent", tmp_path)
    msg = str(excinfo.value)
    assert "nonexistent" in msg
    assert str(tmp_path) in msg
    assert "alpha" in msg  # lists what is available


def test_load_persona_invalid_schema_raises(tmp_path: Path):
    data = _valid_persona_dict("broken")
    del data["true_need"]
    _write_persona(tmp_path, data)
    with pytest.raises(PersonaError):
        load_persona("broken", tmp_path)


def test_load_persona_id_must_match_filename(tmp_path: Path):
    data = _valid_persona_dict("declared_id")
    # Write under a different filename stem than the declared id.
    (tmp_path).mkdir(parents=True, exist_ok=True)
    (tmp_path / "file_stem.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(PersonaError) as excinfo:
        load_persona("file_stem", tmp_path)
    assert "does not match filename" in str(excinfo.value)


def test_list_personas_returns_stems(tmp_path: Path):
    _write_persona(tmp_path, _valid_persona_dict("alpha"))
    _write_persona(tmp_path, _valid_persona_dict("beta"))
    assert list_personas(tmp_path) == ["alpha", "beta"]


def test_list_personas_missing_dir_returns_empty(tmp_path: Path):
    assert list_personas(tmp_path / "does_not_exist") == []


def test_load_all_personas_validates_each(tmp_path: Path):
    _write_persona(tmp_path, _valid_persona_dict("alpha"))
    _write_persona(tmp_path, _valid_persona_dict("beta"))
    personas = load_all_personas(tmp_path)
    assert {p.id for p in personas} == {"alpha", "beta"}


# --- U2: checked-in library coverage -----------------------------------------


def test_repo_library_exists():
    assert _REPO_PERSONAS_DIR.exists(), "personas/ directory must exist"


def test_repo_library_count_between_5_and_10():
    ids = list_personas(_REPO_PERSONAS_DIR)
    assert 5 <= len(ids) <= 10, f"expected 5-10 personas, found {len(ids)}: {ids}"


def test_repo_library_all_validate():
    # Raises PersonaError if any checked-in persona is malformed.
    personas = load_all_personas(_REPO_PERSONAS_DIR)
    assert personas


def test_repo_library_ids_unique_and_match_filenames():
    personas = load_all_personas(_REPO_PERSONAS_DIR)
    ids = [p.id for p in personas]
    assert len(ids) == len(set(ids)), "persona ids must be unique"


def test_repo_library_archetype_and_objection_spread():
    personas = load_all_personas(_REPO_PERSONAS_DIR)
    subjects = {p.discovery.subject.lower() for p in personas}
    archetypes = {p.archetype.lower() for p in personas}
    objections = {p.hidden_objection.lower() for p in personas}
    assert len(subjects) >= 3, f"expected >=3 distinct subjects, got {subjects}"
    assert len(archetypes) >= 3, f"expected >=3 distinct archetypes, got {archetypes}"
    assert len(objections) >= 3, f"expected >=3 distinct objections, got {objections}"


def test_repo_library_urgency_and_budget_spread():
    personas = load_all_personas(_REPO_PERSONAS_DIR)
    urgencies = {p.discovery.urgency.lower() for p in personas}
    budgets = {p.discovery.budget_hint.lower() for p in personas}
    assert len(urgencies) >= 2, f"expected varied urgency, got {urgencies}"
    assert len(budgets) >= 2, f"expected varied budget hints, got {budgets}"


def test_repo_library_has_disqualifier_reveal_rule():
    # AE1 shape: at least one persona ends the call on a disqualifier trigger.
    personas = load_all_personas(_REPO_PERSONAS_DIR)
    trigger_words = ("end the call", "ends the call", "hang up", "end_call", "disqualif")
    has_disqualifier = any(
        any(any(w in rule.lower() for w in trigger_words) for rule in p.reveal_rules)
        for p in personas
    )
    assert has_disqualifier, "expected >=1 persona with a call-ending reveal rule"
