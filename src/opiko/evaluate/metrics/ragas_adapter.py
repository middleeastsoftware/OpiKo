"""RAGAS metric adapter — bridges OpiKo evaluate with RAGAS library."""

from __future__ import annotations

import asyncio

from loguru import logger
from opentelemetry import trace

from opiko.evaluate.judge import JudgeLLM
from opiko.evaluate.models import MetricScore

tracer = trace.get_tracer(__name__)

_METRIC_NAMES = [
    "faithfulness",
    "answer_relevancy",
    "context_precision",
    "context_recall",
    "hallucination",
]


class RagasAdapter:
    """Adapter for RAGAS evaluation metrics.

    Uses RAGAS's built-in LiteLLM support for judge calls.
    JudgeLLM instance is used to extract the model string
    for RAGAS configuration.
    """

    def __init__(self, judge: JudgeLLM) -> None:
        self._judge = judge
        self._model = getattr(judge._client, "_model", "unknown")

    async def _run_metric(
        self,
        metric_name: str,
        query: str,
        answer: str,
        contexts: list[str],
        ground_truth: str | None = None,
    ) -> MetricScore:
        """Run a single RAGAS metric."""
        with tracer.start_as_current_span(
            f"evaluate.ragas.{metric_name}",
        ) as span:
            span.set_attribute("query_length", len(query))
            span.set_attribute("context_count", len(contexts))

            try:
                # Both LLMContextRecall and NoiseSensitivity (hallucination)
                # require a reference answer; skip cleanly when absent.
                if (
                    metric_name in ("context_recall", "hallucination")
                    and ground_truth is None
                ):
                    return MetricScore(
                        name=metric_name,
                        score=0.0,
                        reason="ground_truth not provided; metric skipped",
                    )

                from ragas import SingleTurnSample
                from ragas.metrics import (
                    Faithfulness,
                    NoiseSensitivity,
                    ResponseRelevancy,
                )

                sample_kwargs: dict[str, object] = {
                    "user_input": query,
                    "response": answer,
                    "retrieved_contexts": contexts,
                }
                if ground_truth is not None:
                    sample_kwargs["reference"] = ground_truth

                sample = SingleTurnSample(**sample_kwargs)

                metric_map: dict[str, object] = {
                    "faithfulness": Faithfulness,
                    "answer_relevancy": ResponseRelevancy,
                    "hallucination": NoiseSensitivity,
                }

                # context_precision and context_recall need special handling
                if metric_name == "context_precision":
                    from ragas.metrics import LLMContextPrecisionWithoutReference

                    metric_instance = LLMContextPrecisionWithoutReference(
                        llm=self._get_llm_wrapper(),
                    )
                elif metric_name == "context_recall":
                    from ragas.metrics import LLMContextRecall

                    metric_instance = LLMContextRecall(
                        llm=self._get_llm_wrapper(),
                    )
                else:
                    metric_cls = metric_map[metric_name]
                    metric_kwargs: dict[str, object] = {
                        "llm": self._get_llm_wrapper(),
                    }
                    # ResponseRelevancy (answer_relevancy) also needs embeddings
                    if metric_name == "answer_relevancy":
                        metric_kwargs["embeddings"] = self._get_embeddings_wrapper()
                    metric_instance = metric_cls(**metric_kwargs)  # type: ignore[operator]

                # NOTE: RAGAS calls nest_asyncio.apply() at import time, which
                # cannot patch uvloop. The server therefore runs on the standard
                # asyncio loop (see `opiko serve`, uvicorn loop="asyncio").
                score = await metric_instance.single_turn_ascore(sample)
                score = max(0.0, min(1.0, float(score)))

                span.set_attribute("score", score)
                return MetricScore(name=metric_name, score=score)

            except Exception as exc:
                logger.warning(
                    "RAGAS metric {name} failed: {err}",
                    name=metric_name,
                    err=str(exc),
                )
                return MetricScore(
                    name=metric_name,
                    score=0.0,
                    reason=f"Metric failed: {exc}",
                )

    def _get_llm_wrapper(self) -> object:
        """Wrap the judge model as a RAGAS-compatible LLM.

        RAGAS 0.2 exposes ``LangchainLLMWrapper``; we back it with a
        ``ChatOpenAI`` instance using the resolved judge model and key.
        """
        from langchain_openai import ChatOpenAI
        from ragas.llms import LangchainLLMWrapper

        model = self._model.split("/")[-1]  # strip any "provider/" prefix
        api_key = getattr(self._judge._client, "_api_key", "") or None
        return LangchainLLMWrapper(
            ChatOpenAI(model=model, api_key=api_key, temperature=0.0),
        )

    def _get_embeddings_wrapper(self) -> object:
        """Wrap OpenAI embeddings as a RAGAS-compatible embeddings model.

        Required by metrics such as answer relevancy, which embed the
        generated questions and compare them against the original query.
        """
        from langchain_openai import OpenAIEmbeddings
        from ragas.embeddings import LangchainEmbeddingsWrapper

        api_key = getattr(self._judge._client, "_api_key", "") or None
        return LangchainEmbeddingsWrapper(OpenAIEmbeddings(openai_api_key=api_key))

    async def evaluate_faithfulness(
        self,
        query: str,
        answer: str,
        contexts: list[str],
    ) -> MetricScore:
        return await self._run_metric("faithfulness", query, answer, contexts)

    async def evaluate_answer_relevancy(
        self,
        query: str,
        answer: str,
        contexts: list[str],
    ) -> MetricScore:
        return await self._run_metric("answer_relevancy", query, answer, contexts)

    async def evaluate_context_precision(
        self,
        query: str,
        answer: str,
        contexts: list[str],
        ground_truth: str | None = None,
    ) -> MetricScore:
        return await self._run_metric(
            "context_precision",
            query,
            answer,
            contexts,
            ground_truth,
        )

    async def evaluate_context_recall(
        self,
        query: str,
        answer: str,
        contexts: list[str],
        ground_truth: str | None = None,
    ) -> MetricScore:
        return await self._run_metric(
            "context_recall",
            query,
            answer,
            contexts,
            ground_truth,
        )

    async def evaluate_hallucination(
        self,
        query: str,
        answer: str,
        contexts: list[str],
    ) -> MetricScore:
        return await self._run_metric("hallucination", query, answer, contexts)

    async def evaluate_all(
        self,
        query: str,
        answer: str,
        contexts: list[str],
        ground_truth: str | None = None,
    ) -> list[MetricScore]:
        with tracer.start_as_current_span("evaluate.ragas.evaluate_all") as span:
            span.set_attribute("metrics_count", len(_METRIC_NAMES))
            span.set_attribute("parallel", True)

            tasks = [
                self._run_metric(name, query, answer, contexts, ground_truth)
                for name in _METRIC_NAMES
            ]
            results = await asyncio.gather(*tasks)
            return list(results)
