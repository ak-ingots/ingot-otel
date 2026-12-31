import asyncio
import logging
import os
import threading
import time
import typing as t
from collections.abc import Iterable
from unittest import mock

from ingots.puer import Slot
from ingots.testing import ProjectFixture, ProjectTestCase
from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics.export import InMemoryMetricReader, MetricReader
from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)
from opentelemetry.semconv.attributes.service_attributes import SERVICE_NAME

from ingot_otel import OTelProject
from ingot_otel.otel import OTelUnit

from ..operations.operations_fixtures import (
    PONG,
    OTelShopProject,
    PlainOTelShopProject,
    ShopOTelProject,
    ShopProject,
    WordsProject,
    get_metadata,
    get_points,
    get_span,
    get_spans,
)
from .otel_fixtures import ObservedOTelUnit


class OTelUnitTestCase(ProjectTestCase):
    project = ProjectFixture(OTelShopProject)

    async def test_the_unit_shuts_down_last_at_the_order_9(self) -> None:
        self.assertEqual(OTelUnit.SHUTDOWN_ORDER, 9)

    async def test_the_timeout_of_the_shutdown_is_5_seconds(self) -> None:
        self.assertEqual(OTelUnit.SHUTDOWN_TIMEOUT, 5.0)


class NoHooksTestCase(ProjectTestCase):
    project = ProjectFixture(PlainOTelShopProject)

    async def test_with_no_reader_nor_processor_the_operations_run(self) -> None:
        shop = self.project.shop
        otel = self.project.otel

        result = await self.project.operations.run(
            shop.ping, None, get_metadata(self.project)
        )

        self.assertIs(result, PONG)
        self.assertEqual(list(otel._iter_metric_readers()), [])
        self.assertEqual(list(otel._iter_span_processors()), [])
        self.assertIsInstance(otel.tracer, trace.Tracer)
        self.assertIsInstance(otel.meter, metrics.Meter)


class TwoReadersUnit(ObservedOTelUnit):
    """Each hook yields two."""

    def __init__(self) -> None:
        super().__init__()
        self.second_reader = InMemoryMetricReader()
        self.second_exporter = InMemorySpanExporter()

    @t.override
    def _iter_metric_readers(self) -> Iterable[MetricReader]:
        yield from super()._iter_metric_readers()
        yield self.second_reader

    @t.override
    def _iter_span_processors(self) -> Iterable[SpanProcessor]:
        yield from super()._iter_span_processors()
        yield SimpleSpanProcessor(self.second_exporter)


class TwoReadersProject(OTelProject, ShopProject):
    otel = Slot(TwoReadersUnit)


class HooksTestCase(ProjectTestCase):
    project = ProjectFixture(TwoReadersProject)

    async def test_every_reader_and_processor_of_the_hooks_is_told(self) -> None:
        shop = self.project.shop
        otel = self.project.otel
        await self.project.operations.run(shop.ping, None, get_metadata(self.project))

        self.assertEqual(len(otel.exporter.get_finished_spans()), 1)
        self.assertEqual(len(otel.second_exporter.get_finished_spans()), 1)
        data = otel.second_reader.get_metrics_data()
        self.assertIsNotNone(data)
        self.assertEqual(len(get_points(self.project)), 1)


def get_service_names(project: OTelShopProject) -> tuple[object, object]:
    """The name of the service in the resource of the spans and of the metrics."""
    span = get_span(project)
    data = project.otel.reader.get_metrics_data()
    if data is None:
        raise AssertionError("no metrics were collected")
    return (
        span.resource.attributes[SERVICE_NAME],
        data.resource_metrics[0].resource.attributes[SERVICE_NAME],
    )


class ServiceNameConfigTestCase(ProjectTestCase):
    project = ProjectFixture(OTelShopProject, configs={"OTEL_SERVICE_NAME": "shop"})

    @t.override
    def setUp(self) -> None:
        # the config wins over what the SDK would read
        environ = {"OTEL_SERVICE_NAME": "from-the-sdk"}
        self.enterContext(mock.patch.dict(os.environ, environ))

    async def test_the_name_is_in_the_resource_of_spans_and_metrics(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(shop.ping, None, get_metadata(self.project))

        self.assertEqual(get_service_names(self.project), ("shop", "shop"))


class ServiceNameSdkTestCase(ProjectTestCase):
    project = ProjectFixture(OTelShopProject)

    @t.override
    def setUp(self) -> None:
        environ = {"OTEL_SERVICE_NAME": "from-the-sdk"}
        self.enterContext(mock.patch.dict(os.environ, environ))

    async def test_an_empty_config_leaves_the_name_to_the_sdk(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(shop.ping, None, get_metadata(self.project))

        self.assertEqual(
            get_service_names(self.project), ("from-the-sdk", "from-the-sdk")
        )


class ShutdownOrderTestCase(ProjectTestCase):
    project = ProjectFixture(WordsProject)

    async def test_what_the_other_components_tell_as_they_shut_down_is_exported(
        self,
    ) -> None:
        await self.project.words
        otel = self.project.otel

        await self.project._do_shut_down()

        self.assertEqual([span.name for span in get_spans(self.project)], ["shop.ping"])
        self.assertEqual(sorted(otel.events), ["processor", "reader"])


class ShortOTelUnit(ObservedOTelUnit):
    """The timeout of the shutdown made short, for a test to wait for."""

    SHUTDOWN_TIMEOUT: t.ClassVar[float] = 0.5


class BlockedProcessor(SpanProcessor):
    def __init__(self, release: threading.Event) -> None:
        self.release = release

    @t.override
    def shutdown(self) -> None:
        self.release.wait(30)


class BlockedReader(InMemoryMetricReader):
    def __init__(self, release: threading.Event) -> None:
        super().__init__()
        self.release = release

    @t.override
    def shutdown(self, timeout_millis: float = 30_000, **kwargs: t.Any) -> None:
        self.release.wait(30)


class FailingProcessor(SpanProcessor):
    @t.override
    def shutdown(self) -> None:
        raise RuntimeError("the exporter is gone")


class FailingReader(InMemoryMetricReader):
    @t.override
    def shutdown(self, timeout_millis: float = 30_000, **kwargs: t.Any) -> None:
        raise RuntimeError("the exporter is gone")


class BlockedProcessorUnit(ShortOTelUnit):
    @t.override
    def _iter_span_processors(self) -> Iterable[SpanProcessor]:
        yield BlockedProcessor(self.release)
        yield from super()._iter_span_processors()


class BlockedReaderUnit(ShortOTelUnit):
    @t.override
    def _iter_metric_readers(self) -> Iterable[MetricReader]:
        yield BlockedReader(self.release)
        yield from super()._iter_metric_readers()


class FailingProcessorUnit(ShortOTelUnit):
    @t.override
    def _iter_span_processors(self) -> Iterable[SpanProcessor]:
        yield FailingProcessor()
        yield from super()._iter_span_processors()


class FailingReaderUnit(ShortOTelUnit):
    @t.override
    def _iter_metric_readers(self) -> Iterable[MetricReader]:
        yield FailingReader()
        yield from super()._iter_metric_readers()


def get_project_cls(unit_cls: type[ShortOTelUnit]) -> type[ShopOTelProject]:
    class UnitProject(ShopOTelProject):
        otel = Slot(unit_cls)

    return UnitProject


class BlockedBothUnit(BlockedReaderUnit, BlockedProcessorUnit):
    pass


class SlowProcessor(SpanProcessor):
    def __init__(self, events: list[str]) -> None:
        self.events = events

    @t.override
    def shutdown(self) -> None:
        time.sleep(0.2)
        self.events.append("slow")


class SlowProcessorUnit(ShortOTelUnit):
    @t.override
    def _iter_span_processors(self) -> Iterable[SpanProcessor]:
        yield SlowProcessor(self.events)


class ShutdownTestCase(ProjectTestCase):
    async def create(self, unit_cls: type[ShortOTelUnit]) -> ShopOTelProject:
        project = await ProjectFixture(get_project_cls(unit_cls)).create(self)
        self.addCleanup(project.otel.release.set)  # the thread blocked ends
        return project

    async def shut_down(self, project: ShopOTelProject) -> float:
        """How long the shutdown took, the loop free all the while: its gaps."""
        stamps: list[float] = []

        async def tick() -> None:
            while True:
                stamps.append(time.monotonic())
                await asyncio.sleep(0.01)

        ticker = asyncio.create_task(tick())
        await asyncio.sleep(0.03)
        started = time.monotonic()
        with self.assertLogs(level=logging.WARNING) as logs:
            await project._do_shut_down()
        elapsed = time.monotonic() - started
        ticker.cancel()
        during = [s for s in stamps if started <= s <= started + elapsed]
        marks = [started, *during, started + elapsed]
        gaps = [b - a for a, b in zip(marks, marks[1:])]
        self.assertLess(max(gaps, default=0), 0.25, "the loop was held")
        self.assertTrue(
            [r for r in logs.records if r.name.startswith("ingot_otel")],
            "no warning of the addon",
        )
        self.assertFalse([r for r in logs.records if r.levelno >= logging.ERROR])
        return elapsed

    async def test_a_blocked_processor_holds_the_shutdown_for_the_timeout_at_most(
        self,
    ) -> None:
        project = await self.create(BlockedProcessorUnit)

        elapsed = await self.shut_down(project)

        self.assertLess(elapsed, 0.9)
        self.assertIn("reader", project.otel.events)

    async def test_a_blocked_reader_holds_the_shutdown_for_the_timeout_at_most(
        self,
    ) -> None:
        project = await self.create(BlockedReaderUnit)

        elapsed = await self.shut_down(project)

        self.assertLess(elapsed, 0.9)
        self.assertIn("processor", project.otel.events)

    async def test_both_blocked_hold_the_shutdown_for_one_timeout(self) -> None:
        project = await self.create(BlockedBothUnit)

        elapsed = await self.shut_down(project)

        self.assertLess(elapsed, 0.9)

    async def test_a_slow_export_is_waited_for(self) -> None:
        project = await self.create(SlowProcessorUnit)

        await project._do_shut_down()

        self.assertIn("slow", project.otel.events)

    async def test_a_processor_failing_to_shut_down_fails_nothing(self) -> None:
        project = await self.create(FailingProcessorUnit)

        started = time.monotonic()
        with self.assertLogs(level=logging.WARNING):
            await project._do_shut_down()  # the SDK logs it, at ERROR

        self.assertLess(time.monotonic() - started, 0.4)
        self.assertIn("reader", project.otel.events)

    async def test_a_reader_failing_to_shut_down_is_a_warning(self) -> None:
        project = await self.create(FailingReaderUnit)

        elapsed = await self.shut_down(project)

        self.assertLess(elapsed, 0.4)
        self.assertIn("processor", project.otel.events)
