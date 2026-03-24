"""Context-aware query rewriter using session conversation history."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opiko.generate import BaseLLMClient
from opiko.pre_retrieve.base import BaseQueryTransformer
from opiko.pre_retrieve.models import TransformedQuery

if TYPE_CHECKING:
    from opiko.session.models import SessionTurn


class ContextualRewriter(BaseQueryTransformer):
    """Rewrites a query using conversation context to resolve coreferences.

    When prior turns are available, uses an LLM to resolve pronouns,
    references like "that", "the same", and maintain topic continuity.
    When no context is available, passes the query through unchanged.
    """

    def __init__(
        self,
        client: BaseLLMClient,
        context_turns: list[SessionTurn],
    ) -> None:
        self._client = client
        self._context_turns = context_turns

    async def transform(self, query_text: str) -> list[TransformedQuery]:
        if not self._context_turns:
            return [
                TransformedQuery(
                    original_text=query_text,
                    transformed_text=query_text,
                    strategy="contextual_passthrough",
                )
            ]

        history_lines: list[str] = []
        for turn in self._context_turns:
            line = f"Q: {turn.query_text}"
            if turn.result_summary:
                # Truncate long summaries to keep prompt concise
                summary = turn.result_summary[:500]
                line += f"\nResults: {summary}"
            history_lines.append(line)

        history_block = "\n\n".join(history_lines)

        prompt = (
            "Given the following conversation history between a user and a "
            "document search system:\n\n"
            f"{history_block}\n\n"
            "The user now asks:\n"
            f"{query_text}\n\n"
            "Rewrite this query to be fully self-contained, resolving any "
            "references to prior turns (pronouns like 'it', 'they', 'that', "
            "phrases like 'the same', 'those results', etc.) and maintaining "
            "topic continuity. If the query is already self-contained, return "
            "it unchanged. Return only the rewritten query, nothing else."
        )

        rewritten = await self._client.complete(prompt)
        rewritten = rewritten.strip()

        # If LLM returns empty or identical, use original
        if not rewritten:
            rewritten = query_text

        return [
            TransformedQuery(
                original_text=query_text,
                transformed_text=rewritten,
                strategy="contextual_rewrite",
                metadata={"context_turns_used": len(self._context_turns)},
            )
        ]
