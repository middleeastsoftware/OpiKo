"""Eval engine — orchestrates all evaluation metrics."""

from __future__ import annotations

import asyncio
import time

from loguru import logger as log
from opentelemetry import trace

from opiko.evaluate.feedback import FeedbackAnalyzer
from opiko.evaluate.logger import EvalLogger
from opiko.evaluate.metrics.citation import CitationAccuracyMetric
from opiko.evaluate.metrics.ragas_adapter import RagasAdapter
from opiko.evaluate.models import (
    BatchEvalResult,
    EvalRequest,
    EvalResult,
    EvalSummary,
    MetricScore,
)
from opiko.shared.config import OpiKoSettings
from opiko.shared.settings_resolver import SettingsResolver

tracer = trace.get_tracer(__name__)

# Default equal weights
_DEFAULT_WEIGHTS: dict[str, float] = {
    "faithfulness": 0.25,
    "answer_relevancy": 0.20,
    "context_precision": 0.15,
    "context_recall": 0.15,
    "hallucination": 0.15,
    "citation_accuracy": 0.10,
}


class EvalEngine:
    """Orchestrate RAGAS metrics, citation accuracy, feedback, and logging."""

    def __init__(
        self,
        ragas: RagasAdapter,
        citation_metric: CitationAccuracyMetric,
        feedback_analyzer: FeedbackAnalyzer,
        logger: EvalLogger,
        settings: OpiKoSettings | SettingsResolver,
    ) -> None:
        self._ragas = ragas
        self._citation = citation_metric
        self._feedback = feedback_analyzer
        self._logger = logger
        self._settings = settings
        self._weights = settings.evaluate_metric_weights or _DEFAULT_WEIGHTS

    async def evaluate(self, request: EvalRequest) -> EvalResult:
        start = time.perf_counter()

        with tracer.start_as_current_span("evaluate.engine.evaluate") as span:
            span.set_attribute("query_length", len(request.query_text))
            span.set_attribute("context_count", len(request.context_chunks))
            span.set_attribute("has_citations", request.citations is not None)

            # Run RAGAS metrics
            contexts = [c.content for c in request.context_chunks]

            if request.query_graph_context and request.query_graph_context.strip():
                contexts.append(f"[Knowledge Graph Context]\n{request.query_graph_context}")

            if request.chunk_graph_contexts:
                for chunk in request.context_chunks:
                    ctx = request.chunk_graph_contexts.get(str(chunk.chunk_id))
                    if ctx and ctx.strip():
                        contexts.append(f"[Graph Context — chunk {chunk.chunk_id}]\n{ctx}")

            ragas_scores = await self._ragas.evaluate_all(
                request.query_text,
                request.answer,
                contexts,
                request.ground_truth,
            )

            # Run citation metric
            if request.citations:
                citation_score = await self._citation.evaluate(
                    request.answer,
                    request.citations,
                    request.context_chunks,
                )
            else:
                citation_score = MetricScore(
                    name="citation_accuracy",
                    score=0.0,
                    reason="No citations provided",
                )

            # Collect all metrics
            all_metrics = [*list(ragas_scores), citation_score]
            score_map = {m.name: m.score for m in all_metrics}

            # Calculate weighted overall score
            # Hallucination is inverted: higher = worse
            weighted_sum = 0.0
            total_weight = 0.0
            for metric_name, weight in self._weights.items():
                raw_score = score_map.get(metric_name, 0.0)
                if metric_name == "hallucination":
                    raw_score = 1.0 - raw_score
                weighted_sum += raw_score * weight
                total_weight += weight

            overall = weighted_sum / total_weight if total_weight > 0 else 0.0

            latency_ms = (time.perf_counter() - start) * 1000
            result = EvalResult(
                query_text=request.query_text,
                faithfulness=score_map.get("faithfulness", 0.0),
                answer_relevancy=score_map.get("answer_relevancy", 0.0),
                context_precision=score_map.get("context_precision", 0.0),
                context_recall=score_map.get("context_recall", 0.0),
                hallucination=score_map.get("hallucination", 0.0),
                citation_accuracy=score_map.get("citation_accuracy", 0.0),
                overall_score=overall,
                metrics=all_metrics,
                feedback_target=None,
                feedback_reason=None,
                needs_retry=False,
                judge_model=self._settings.evaluate_judge_model,
                latency_ms=latency_ms,
            )

            # Run feedback analysis
            target, reason, retry = self._feedback.analyze(result)
            if target is not None:
                result = EvalResult(
                    **{
                        **result.model_dump(),
                        "feedback_target": target,
                        "feedback_reason": reason,
                        "needs_retry": retry,
                    },
                )

            # Log (never propagate errors)
            try:
                await self._logger.log(result, answer=request.answer)
            except Exception:
                log.warning("Failed to log eval result {id}", id=result.id)

            return result

    async def evaluate_batch(
        self,
        requests: list[EvalRequest],
    ) -> BatchEvalResult:
        with tracer.start_as_current_span("evaluate.engine.evaluate_batch") as span:
            semaphore = asyncio.Semaphore(10)

            async def _run(req: EvalRequest) -> EvalResult:
                async with semaphore:
                    return await self.evaluate(req)

            results = await asyncio.gather(*[_run(r) for r in requests])

            n = len(results)

            def _avg(attr: str) -> float:
                if not n:
                    return 0.0
                return sum(getattr(r, attr) for r in results) / n

            summary = EvalSummary(
                total=n,
                avg_faithfulness=_avg("faithfulness"),
                avg_answer_relevancy=_avg("answer_relevancy"),
                avg_context_precision=_avg("context_precision"),
                avg_context_recall=_avg("context_recall"),
                avg_hallucination=_avg("hallucination"),
                avg_citation_accuracy=_avg("citation_accuracy"),
                avg_overall_score=_avg("overall_score"),
                below_threshold_count=sum(
                    1
                    for r in results
                    if r.overall_score < self._settings.evaluate_overall_threshold
                ),
            )

            span.set_attribute("total_requests", n)
            span.set_attribute("below_threshold_count", summary.below_threshold_count)

            return BatchEvalResult(results=list(results), summary=summary)
