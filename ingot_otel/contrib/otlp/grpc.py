"""The unit of OTLP by gRPC, of the extra ``otlp-grpc``."""

__all__ = ("OTelOtlpGrpcUnit",)

import typing as t
from collections.abc import Iterable

from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics.export import (
    MetricReader,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from ingot_otel.otel import OTelUnit


class OTelOtlpGrpcUnit(OTelUnit):
    """
    Sends the metrics and the spans by OTLP over gRPC. The address, the
    interval and the headers are those of the standard variables of the SDK.
    """

    @t.override
    def _iter_metric_readers(self) -> Iterable[MetricReader]:
        yield from super()._iter_metric_readers()
        yield PeriodicExportingMetricReader(OTLPMetricExporter())

    @t.override
    def _iter_span_processors(self) -> Iterable[SpanProcessor]:
        yield from super()._iter_span_processors()
        yield BatchSpanProcessor(OTLPSpanExporter())
