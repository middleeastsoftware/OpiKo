"""Judge LLM — domain wrapper for evaluation LLM calls."""

from __future__ import annotations

from opiko.generate.llm.base import BaseLLMClient


class JudgeLLM:
    """Thin wrapper over BaseLLMClient for evaluation judge calls."""

    def __init__(self, client: BaseLLMClient) -> None:
        self._client = client

    async def complete(self, prompt: str) -> str:
        return await self._client.complete(prompt)

    async def complete_json(self, prompt: str) -> dict:
        return await self._client.complete_json(prompt)
