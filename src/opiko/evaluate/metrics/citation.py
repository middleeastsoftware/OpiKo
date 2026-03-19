"""Custom citation accuracy metric — LLM-as-judge verification."""

from __future__ import annotations

import asyncio
import re

from loguru import logger
from opentelemetry import trace

from opiko.evaluate.judge import JudgeLLM
from opiko.evaluate.models import EvalChunk, EvalCitation, MetricScore

tracer = trace.get_tracer(__name__)

_MARKER_RE = re.compile(r"\[(\d+)\]")

_VERIFY_PROMPT = (
    "Does the following passage support the claim?\n"
    "Claim: {claim}\n"
    "Passage: {passage}\n"
    'Answer with exactly "yes" or "no".'
)


class CitationAccuracyMetric:
    """Verify inline [N] citation markers against source chunks."""

    def __init__(
        self,
        judge: JudgeLLM,
        max_concurrency: int = 5,
    ) -> None:
        self._judge = judge
        self._semaphore = asyncio.Semaphore(max_concurrency)

    async def evaluate(
        self,
        answer: str,
        citations: list[EvalCitation],
        context_chunks: list[EvalChunk],
    ) -> MetricScore:
        with tracer.start_as_current_span("evaluate.citation.evaluate") as span:
            markers = _MARKER_RE.findall(answer)
            span.set_attribute("citation_count", len(citations))

            if not markers:
                span.set_attribute("verified_count", 0)
                span.set_attribute("score", 0.0)
                return MetricScore(
                    name="citation_accuracy",
                    score=0.0,
                    reason="No citations found in answer",
                )

            # Build chunk lookup by index
            chunk_by_index: dict[int, EvalChunk] = {
                i: c for i, c in enumerate(context_chunks)
            }

            # Verify each citation
            tasks = []
            for citation in citations:
                claim = self._extract_claim(answer, citation.index + 1)
                chunk = chunk_by_index.get(citation.index)
                tasks.append(self._verify_one(claim, chunk))

            results = await asyncio.gather(*tasks)
            verified = sum(results)
            total = len(citations)
            score = verified / total if total > 0 else 0.0
            score = max(0.0, min(1.0, score))

            span.set_attribute("verified_count", verified)
            span.set_attribute("score", score)

            return MetricScore(
                name="citation_accuracy",
                score=score,
                reason=f"{verified}/{total} citations verified",
            )

    def _extract_claim(self, answer: str, marker_num: int) -> str:
        """Extract ~200 chars surrounding [N] marker."""
        pattern = f"[{marker_num}]"
        pos = answer.find(pattern)
        if pos == -1:
            return ""
        start = max(0, pos - 100)
        end = min(len(answer), pos + len(pattern) + 100)
        return answer[start:end]

    async def _verify_one(
        self,
        claim: str,
        chunk: EvalChunk | None,
    ) -> bool:
        """Verify a single citation. Returns True if verified."""
        if not claim or chunk is None:
            return False
        async with self._semaphore:
            try:
                prompt = _VERIFY_PROMPT.format(
                    claim=claim,
                    passage=chunk.content,
                )
                response = await self._judge.complete(prompt)
                return response.strip().lower().startswith("yes")
            except Exception as exc:
                logger.warning(
                    "Citation verification failed: {err}",
                    err=str(exc),
                )
                return False
