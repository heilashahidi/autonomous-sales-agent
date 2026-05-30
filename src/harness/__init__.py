"""Synthetic-prospect evaluation harness.

Drives the shipped sales agent (``sales_agent``) against hand-crafted synthetic
prospects in a text-first, two-LLM loop, producing a transcript plus a row of
deterministic ground-truth booleans per call. The harness imports the agent's
public surface; the agent never imports the harness.
"""

from __future__ import annotations
