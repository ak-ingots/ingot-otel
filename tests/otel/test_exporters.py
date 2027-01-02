"""The exporters: where the metrics and the traces go, each by a slot."""

import typing as t
from collections.abc import Iterable

from ingots.puer import Slot
from ingots.testing import ProjectFixture, ProjectTestCase
from opentelemetry.sdk.metrics.export import InMemoryMetricReader, MetricReader
from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)

from ingot_otel import OTelProject
from ingot_otel.otel import OTelMetricsExporter, OTelTracesExporter, OTelUnit

from ..operations.operations_fixtures import ShopProject, get_metadata


class AppMetricsExporter(OTelMetricsExporter):
    def __init__(self) -> None:
        super().__init__()
        self.reader = InMemoryMetricReader()

    @t.override
    def _iter_readers(self) -> Iterable[MetricReader]:
        yield from super()._iter_readers()
        yield self.reader


class AppTracesExporter(OTelTracesExporter):
    def __init__(self) -> None:
        super().__init__()
        self.spans = InMemorySpanExporter()

    @t.override
    def _iter_processors(self) -> Iterable[SpanProcessor]:
        yield from super()._iter_processors()
        yield SimpleSpanProcessor(self.spans)


class AppUnit(OTelUnit):
    metrics_exporter = Slot(AppMetricsExporter)
    traces_exporter = Slot(AppTracesExporter)


class HookedUnit(AppUnit):
    """Hooks of its own, beside the exporters of its slots."""

    def __init__(self) -> None:
        super().__init__()
        self.reader = InMemoryMetricReader()
        self.spans = InMemorySpanExporter()

    @t.override
    def _iter_metric_readers(self) -> Iterable[MetricReader]:
        yield from super()._iter_metric_readers()
        yield self.reader

    @t.override
    def _iter_span_processors(self) -> Iterable[SpanProcessor]:
        yield from super()._iter_span_processors()
        yield SimpleSpanProcessor(self.spans)


class AppProject(OTelProject, ShopProject):
    otel = Slot(AppUnit)


class HookedProject(OTelProject, ShopProject):
    otel = Slot(HookedUnit)


def get_metric_names(reader: InMemoryMetricReader) -> list[str]:
    data = reader.get_metrics_data()
    return [
        metric.name
        for resource in (data.resource_metrics if data else ())
        for scope in resource.scope_metrics
        for metric in scope.metrics
    ]


class ExportersTestCase(ProjectTestCase):
    project = ProjectFixture(AppProject)

    async def test_the_exporters_of_an_application_are_told_the_operations(
        self,
    ) -> None:
        otel: t.Any = self.project.otel
        metadata = get_metadata(self.project)

        await self.project.operations.run(self.project.shop.ping, None, metadata)

        self.assertEqual(
            get_metric_names(otel.metrics_exporter.reader),
            ["ingots.operation.duration"],
        )
        spans = otel.traces_exporter.spans.get_finished_spans()
        self.assertEqual(len(spans), 1)


class HooksTestCase(ProjectTestCase):
    project = ProjectFixture(HookedProject)

    async def test_the_hooks_of_the_unit_add_theirs_beside_those_of_the_slots(
        self,
    ) -> None:
        otel: t.Any = self.project.otel
        metadata = get_metadata(self.project)

        await self.project.operations.run(self.project.shop.ping, None, metadata)

        for reader in (otel.reader, otel.metrics_exporter.reader):
            self.assertEqual(get_metric_names(reader), ["ingots.operation.duration"])
        for spans in (otel.spans, otel.traces_exporter.spans):
            self.assertEqual(len(spans.get_finished_spans()), 1)
