"""The exporters: where the metrics and the traces go, a strategy of each."""

__all__ = ("OTelMetricsExporter", "OTelTracesExporter")

from collections.abc import Iterable

from ingots.puer import Entity
from opentelemetry.sdk.metrics.export import MetricReader
from opentelemetry.sdk.trace import SpanProcessor


class OTelMetricsExporter(Entity):
    """Where the metrics go, by the readers of :meth:`_iter_readers`: nowhere."""

    def _iter_readers(self) -> Iterable[MetricReader]:
        """The readers of the provider, called once, as the unit is configured."""
        yield from ()


class OTelTracesExporter(Entity):
    """Where the spans go, by the processors of :meth:`_iter_processors`: nowhere."""

    def _iter_processors(self) -> Iterable[SpanProcessor]:
        """The processors of the provider, called once, as the unit is configured."""
        yield from ()
