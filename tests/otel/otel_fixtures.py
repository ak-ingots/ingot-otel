"""
The unit of OpenTelemetry of a test: the SDK's own in-memory reader and
exporter, as the design asks, and a log of what the providers were told to
do, in the order they did it.
"""

import threading
import typing as t
from collections.abc import Iterable

from opentelemetry.sdk.metrics.export import InMemoryMetricReader, MetricReader
from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)

from ingot_otel.otel import OTelUnit


class RecordingReader(InMemoryMetricReader):
    """Tells ``events`` when it is shut down."""

    def __init__(self, events: list[str]) -> None:
        super().__init__()
        self.events = events

    @t.override
    def shutdown(self, timeout_millis: float = 30_000, **kwargs: t.Any) -> None:
        self.events.append("reader")
        super().shutdown(timeout_millis, **kwargs)


class RecordingProcessor(SimpleSpanProcessor):
    """Tells ``events`` when it is shut down."""

    def __init__(self, exporter: InMemorySpanExporter, events: list[str]) -> None:
        super().__init__(exporter)
        self.events = events

    @t.override
    def shutdown(self) -> None:
        self.events.append("processor")
        super().shutdown()


class ObservedOTelUnit(OTelUnit):
    """
    The unit of a test: its ``reader`` and ``exporter`` are what a test reads,
    never the providers of the process. The hooks yield the recording ones.
    """

    def __init__(self) -> None:
        super().__init__()
        self.events: list[str] = []
        self.release = threading.Event()
        # made here, not in the hooks: a unit that never calls them leaves a
        # test reading nothing, not failing on a missing attribute
        self.reader = RecordingReader(self.events)
        self.exporter = InMemorySpanExporter()

    @t.override
    def _iter_metric_readers(self) -> Iterable[MetricReader]:
        yield self.reader

    @t.override
    def _iter_span_processors(self) -> Iterable[SpanProcessor]:
        yield RecordingProcessor(self.exporter, self.events)
