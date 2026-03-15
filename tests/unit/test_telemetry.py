"""Tests for telemetry setup."""

from __future__ import annotations

from unittest.mock import patch

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider

from opiko.shared.config import OpiKoSettings
from opiko.shared.telemetry import setup_telemetry, shutdown_telemetry


def test_disabled_noop() -> None:
    settings = OpiKoSettings(otel_enabled=False)
    setup_telemetry(settings)
    provider = trace.get_tracer_provider()
    # When disabled, the provider should NOT be a TracerProvider from the SDK
    assert not isinstance(provider, TracerProvider)


def test_enabled_configures_provider() -> None:
    settings = OpiKoSettings(otel_enabled=True, otel_endpoint="http://localhost:4317")
    with patch(
        "opiko.shared.telemetry.OTLPSpanExporter",
    ) as mock_exporter:
        mock_exporter.return_value = mock_exporter
        setup_telemetry(settings)

        provider = trace.get_tracer_provider()
        assert isinstance(provider, TracerProvider)

        mock_exporter.assert_called_once_with(endpoint="http://localhost:4317")

        # Clean up: shutdown and reset
        shutdown_telemetry()
        trace.set_tracer_provider(trace.NoOpTracerProvider())
