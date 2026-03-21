"""Feedback analyzer — routes failing metrics to pipeline targets."""

from __future__ import annotations

from opiko.evaluate.models import EvalResult
from opiko.shared.config import OpiKoSettings
from opiko.shared.settings_resolver import SettingsResolver

# Mapping: (metric_name, target, is_inverted)
# is_inverted=True means higher score = worse (hallucination)
_ROUTING_TABLE: list[tuple[str, str, bool]] = [
    ("context_precision", "retrieve", False),
    ("context_recall", "retrieve", False),
    ("faithfulness", "refine", False),
    ("hallucination", "refine", True),
    ("answer_relevancy", "generate", False),
    ("citation_accuracy", "generate", False),
]


class FeedbackAnalyzer:
    """Analyze evaluation results and route feedback to pipeline targets.

    Pure computation — no I/O. Synchronous.
    """

    def __init__(self, settings: OpiKoSettings | SettingsResolver) -> None:
        self._thresholds: dict[str, float] = {
            "context_precision": settings.evaluate_context_precision_threshold,
            "context_recall": settings.evaluate_context_recall_threshold,
            "faithfulness": settings.evaluate_faithfulness_threshold,
            "hallucination": settings.evaluate_hallucination_threshold,
            "answer_relevancy": settings.evaluate_answer_relevancy_threshold,
            "citation_accuracy": settings.evaluate_citation_accuracy_threshold,
        }
        self._auto_retry = settings.evaluate_auto_retry

    def analyze(
        self,
        result: EvalResult,
    ) -> tuple[str | None, str | None, bool]:
        """Analyze an EvalResult and determine feedback routing.

        Returns:
            (feedback_target, feedback_reason, needs_retry)
        """
        scores: dict[str, float] = {
            "context_precision": result.context_precision,
            "context_recall": result.context_recall,
            "faithfulness": result.faithfulness,
            "hallucination": result.hallucination,
            "answer_relevancy": result.answer_relevancy,
            "citation_accuracy": result.citation_accuracy,
        }

        # Find all failing metrics with their deviations
        failures: list[tuple[str, str, float, float, float]] = []

        for metric_name, target, is_inverted in _ROUTING_TABLE:
            score = scores[metric_name]
            threshold = self._thresholds[metric_name]

            if is_inverted:
                if score > threshold:
                    denom = 1.0 - threshold if threshold < 1.0 else 1.0
                    deviation = (score - threshold) / denom
                    failures.append(
                        (metric_name, target, score, threshold, deviation),
                    )
            else:
                if score < threshold:
                    deviation = (
                        (threshold - score) / threshold if threshold > 0 else 1.0
                    )
                    failures.append(
                        (metric_name, target, score, threshold, deviation),
                    )

        if not failures:
            return None, None, False

        # Pick worst deviation as primary target
        failures.sort(key=lambda x: x[4], reverse=True)
        primary_target = failures[0][1]

        # Build reason string listing all failures
        reasons = []
        for metric_name, _, score, threshold, _ in failures:
            direction = "above" if metric_name == "hallucination" else "below"
            reasons.append(
                f"{metric_name} ({score:.2f}) {direction} threshold ({threshold:.2f})",
            )

        reason = ". ".join(reasons) + "."
        needs_retry = self._auto_retry

        return primary_target, reason, needs_retry
