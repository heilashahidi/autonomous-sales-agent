"""Tests for the Envelope contract and its tool-input-schema generation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from sales_agent.contracts.envelope import Envelope, envelope_tool_input_schema


class TestEnvelopeParsing:
    def test_minimal_valid_envelope_parses(self) -> None:
        env = Envelope.model_validate(
            {"text": "hello", "events": [], "state_updates": {}}
        )
        assert env.text == "hello"
        assert env.events == []
        assert env.state_updates.discovery is None

    def test_envelope_with_events_and_state(self) -> None:
        env = Envelope.model_validate(
            {
                "text": "Got it, math help.",
                "events": [
                    {"type": "discovery_question_asked", "field": "grade"}
                ],
                "state_updates": {"discovery": {"subject": "math"}},
            }
        )
        assert len(env.events) == 1
        assert env.state_updates.discovery is not None
        assert env.state_updates.discovery.subject == "math"

    def test_empty_text_allowed(self) -> None:
        # Empty text is permitted (greeting variants, terminal escalation turns).
        env = Envelope.model_validate(
            {"text": "", "events": [{"type": "book_trial"}], "state_updates": {"booked": True}}
        )
        assert env.text == ""


class TestEnvelopeRejection:
    def test_missing_text_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Envelope.model_validate({"events": [], "state_updates": {}})

    def test_missing_events_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Envelope.model_validate({"text": "hi", "state_updates": {}})

    def test_missing_state_updates_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Envelope.model_validate({"text": "hi", "events": []})

    def test_extra_top_level_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Envelope.model_validate(
                {"text": "hi", "events": [], "state_updates": {}, "extra": "no"}
            )

    def test_unknown_event_type_rejected(self) -> None:
        # Origin AE4: parser must reject malformed envelopes, not paper over them.
        with pytest.raises(ValidationError):
            Envelope.model_validate(
                {
                    "text": "hi",
                    "events": [{"type": "made_up_event"}],
                    "state_updates": {},
                }
            )

    def test_extra_state_update_field_rejected(self) -> None:
        # ADV-1 protection: typos in state_updates must surface as errors,
        # not silently bypass harness scoring.
        with pytest.raises(ValidationError):
            Envelope.model_validate(
                {
                    "text": "hi",
                    "events": [],
                    "state_updates": {"made_up_key": True},
                }
            )


class TestFieldOrdering:
    def test_text_is_first_field_in_model_fields(self) -> None:
        # Voice forward-compat (Key Technical Decision #3): text must be the first
        # property in the schema so streaming consumers can split it off cleanly.
        field_names = list(Envelope.model_fields.keys())
        assert field_names[0] == "text", (
            f"text must be first; got order {field_names}"
        )
        assert field_names == ["text", "events", "state_updates"]

    def test_json_schema_properties_have_text_first(self) -> None:
        schema = Envelope.model_json_schema()
        property_order = list(schema["properties"].keys())
        assert property_order[0] == "text"


class TestToolInputSchema:
    def test_schema_is_self_contained(self) -> None:
        # No $ref or $defs should leak — the cleanup step inlines everything.
        schema = envelope_tool_input_schema()
        _assert_no_refs(schema)
        assert "$defs" not in schema

    def test_schema_has_top_level_object_type(self) -> None:
        schema = envelope_tool_input_schema()
        assert schema["type"] == "object"

    def test_additional_properties_false_everywhere(self) -> None:
        schema = envelope_tool_input_schema()
        _assert_additional_properties_false(schema)

    def test_text_property_first_in_schema(self) -> None:
        schema = envelope_tool_input_schema()
        props = list(schema["properties"].keys())
        assert props[0] == "text"

    def test_required_fields_listed(self) -> None:
        schema = envelope_tool_input_schema()
        assert set(schema["required"]) == {"text", "events", "state_updates"}

    def test_schema_idempotent(self) -> None:
        # The cleanup walks should produce the same schema on repeat calls.
        a = envelope_tool_input_schema()
        b = envelope_tool_input_schema()
        assert a == b


def _assert_no_refs(node: object) -> None:
    if isinstance(node, dict):
        assert "$ref" not in node, f"$ref leaked into schema at {node!r}"
        for value in node.values():
            _assert_no_refs(value)
    elif isinstance(node, list):
        for item in node:
            _assert_no_refs(item)


def _assert_additional_properties_false(node: object) -> None:
    if isinstance(node, dict):
        if node.get("type") == "object":
            assert node.get("additionalProperties") is False, (
                f"object lacks additionalProperties: false at {node!r}"
            )
        for value in node.values():
            _assert_additional_properties_false(value)
    elif isinstance(node, list):
        for item in node:
            _assert_additional_properties_false(item)
