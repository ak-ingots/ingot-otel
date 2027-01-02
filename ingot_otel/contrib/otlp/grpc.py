"""OTLP by gRPC, of the extra ``otlp-grpc``: the exporters, the unit of both."""

__all__ = (
    "OTelOtlpGrpcMetricsExporter",
    "OTelOtlpGrpcTracesExporter",
    "OTelOtlpGrpcUnit",
)

import typing as t
from collections.abc import Iterable

from ingots.puer import Slot
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics.export import (
    MetricReader,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from ingot_otel.otel import OTelMetricsExporter, OTelTracesExporter, OTelUnit


class OTelOtlpGrpcMetricsExporter(OTelMetricsExporter):
    """Sends the metrics, by the interval and as the project shuts down."""

    @t.override
    def _iter_readers(self) -> Iterable[MetricReader]:
        yield from super()._iter_readers()
        yield PeriodicExportingMetricReader(OTLPMetricExporter())


class OTelOtlpGrpcTracesExporter(OTelTracesExporter):
    """Sends the spans, in batches."""

    @t.override
    def _iter_processors(self) -> Iterable[SpanProcessor]:
        yield from super()._iter_processors()
        yield BatchSpanProcessor(OTLPSpanExporter())


class OTelOtlpGrpcUnit(OTelUnit):
    """
    Sends the metrics and the spans by OTLP over gRPC. The address, the
    interval and the headers are those of the standard variables of the SDK.
    """

    # as wide as those of the base: a subclass may put another exporter there
    metrics_exporter: Slot[OTelMetricsExporter] = Slot(OTelOtlpGrpcMetricsExporter)
    traces_exporter: Slot[OTelTracesExporter] = Slot(OTelOtlpGrpcTracesExporter)
