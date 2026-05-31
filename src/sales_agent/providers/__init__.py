"""Provider-agnostic LLM access for the agent (LangChain-backed).

This package is the seam that lets the agent run on OpenAI or Anthropic without
the conversation logic knowing which. ``chat.build_structured_model`` returns a
LangChain runnable that takes chat messages and returns a validated Pydantic
object (the agent's ``Envelope`` or the harness's ``ProspectReply``), so callers
never touch a provider SDK directly.
"""

from __future__ import annotations
