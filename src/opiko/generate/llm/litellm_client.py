"""LiteLLM-backed LLM client."""

from __future__ import annotations

import json
import re

import litellm
from opentelemetry import trace

from opiko.generate.llm.base import BaseLLMClient

tracer = trace.get_tracer(__name__)

# Regex to strip markdown code fences
_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?\s*```$", re.DOTALL)


class LiteLLMClient(BaseLLMClient):
    """LLM client using LiteLLM for multi-provider support.

    Model string follows litellm conventions:
    - OpenAI: "gpt-4o", "gpt-4o-mini"
    - Anthropic: "anthropic/claude-3-5-sonnet-20241022"
    - Azure: "azure/<deployment>"
    - Cohere: "cohere/command-r-plus"
    - Ollama: "ollama/<model>"
    """

    def __init__(
        self,
        model: str,
        temperature: float = 0.7,
        max_tokens: int = 1000,
        api_key: str | None = None,
        api_base: str | None = None,
        **kwargs: object,
    ) -> None:
        self._model = model
        self._temperature = max(0.0, min(2.0, temperature))
        self._max_tokens = max_tokens
        self._api_key = api_key
        self._api_base = api_base
        self._extra = kwargs

    def _infer_provider(self) -> str:
        """Infer provider name from model string prefix."""
        if "/" in self._model:
            return self._model.split("/")[0]
        return "openai"

    async def _call(
        self,
        messages: list[dict[str, str]],
        **overrides: object,
    ) -> str:
        with tracer.start_as_current_span("llm.complete") as span:
            provider = self._infer_provider()
            span.set_attribute("llm.model", self._model)
            span.set_attribute("llm.provider", provider)
            span.set_attribute("llm.temperature", self._temperature)

            kwargs: dict = {
                "model": self._model,
                "messages": messages,
                "temperature": self._temperature,
                "max_tokens": self._max_tokens,
            }
            if self._api_key:
                kwargs["api_key"] = self._api_key
            if self._api_base:
                kwargs["api_base"] = self._api_base
            kwargs.update(overrides)

            response = await litellm.acompletion(**kwargs)
            content = response.choices[0].message.content or ""

            span.set_attribute(
                "llm.prompt_length",
                sum(len(m.get("content", "")) for m in messages),
            )
            span.set_attribute("llm.response_length", len(content))
            return content

    async def complete(self, prompt: str) -> str:
        return await self._call([{"role": "user", "content": prompt}])

    async def complete_json(self, prompt: str) -> dict:
        raw = await self.complete(prompt)
        text = raw.strip()
        # Strip markdown code fences
        match = _FENCE_RE.match(text)
        if match:
            text = match.group(1).strip()
        try:
            return json.loads(text)
        except (json.JSONDecodeError, ValueError) as exc:
            msg = f"Unparseable JSON response: {raw}"
            raise ValueError(msg) from exc

    async def complete_messages(
        self,
        messages: list[dict[str, str]],
    ) -> str:
        return await self._call(messages)
