"""Per-turn agent output contract.

``text`` is the first declared field — this ordering preserves forward
compatibility with streaming-voice migration (a future consumer can split
``text`` tokens off into TTS without breaking callers that consume the whole
envelope).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from sales_agent.contracts.events import Event
from sales_agent.contracts.state import StateUpdates


class Envelope(BaseModel):
    """Single JSON envelope emitted by the agent per turn.

    Field order is locked: ``text`` first, then ``events``, then ``state_updates``.
    """

    model_config = ConfigDict(extra="forbid")

    text: str
    events: list[Event]
    state_updates: StateUpdates


def envelope_tool_input_schema() -> dict[str, Any]:
    """Return ``Envelope``'s JSON Schema, cleaned for Anthropic tool ``input_schema``.

    Pydantic 2 generates JSON Schemas using ``$ref`` + ``$defs`` and emits
    ``additionalProperties`` only on models that set ``extra='forbid'``. Anthropic's
    tool ``input_schema`` validator is happiest with self-contained schemas where
    every object explicitly forbids extras. This helper:

    1. Generates the base schema via ``Envelope.model_json_schema()``.
    2. Inlines every ``$ref`` (resolving via ``$defs``) so the schema is self-contained.
    3. Walks every nested object and sets ``additionalProperties: false`` if absent.
    4. Drops Pydantic-internal metadata keys (``title``) that add noise without
       changing structural validation.

    The returned dict is suitable for passing to::

        client.messages.create(
            tools=[{"name": "emit_envelope", "input_schema": envelope_tool_input_schema(), ...}],
            tool_choice={"type": "tool", "name": "emit_envelope"},
            ...
        )
    """
    raw = Envelope.model_json_schema(mode="serialization")
    defs = raw.pop("$defs", {})
    schema = _inline_refs(raw, defs)
    _enforce_additional_properties_false(schema)
    _strip_keys(schema, {"title"})
    return schema


def _inline_refs(node: Any, defs: dict[str, Any]) -> Any:
    """Recursively replace every ``$ref`` with the referenced definition."""
    if isinstance(node, dict):
        if "$ref" in node and node["$ref"].startswith("#/$defs/"):
            ref_name = node["$ref"].split("/")[-1]
            inlined = _inline_refs(defs[ref_name], defs)
            # Merge any sibling keys from the $ref node (rare but possible)
            for key, value in node.items():
                if key == "$ref":
                    continue
                inlined[key] = _inline_refs(value, defs)
            return inlined
        return {k: _inline_refs(v, defs) for k, v in node.items()}
    if isinstance(node, list):
        return [_inline_refs(item, defs) for item in node]
    return node


def _enforce_additional_properties_false(node: Any) -> None:
    """Walk the schema; on every object node, ensure additionalProperties is False."""
    if isinstance(node, dict):
        if node.get("type") == "object" and "additionalProperties" not in node:
            node["additionalProperties"] = False
        for value in node.values():
            _enforce_additional_properties_false(value)
    elif isinstance(node, list):
        for item in node:
            _enforce_additional_properties_false(item)


def _strip_keys(node: Any, keys: set[str]) -> None:
    """Recursively remove keys from every dict node in the schema."""
    if isinstance(node, dict):
        for key in keys & node.keys():
            del node[key]
        for value in node.values():
            _strip_keys(value, keys)
    elif isinstance(node, list):
        for item in node:
            _strip_keys(item, keys)
