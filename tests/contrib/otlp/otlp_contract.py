"""
What a unit of OTLP does, whatever its transport: a contract the test cases
of each unit run, telling it the unit and the receiver that speaks it.
"""

import asyncio
import os
import pathlib
import subprocess
import sys
import time
import typing as t
import unittest
from collections.abc import Iterable
from unittest import mock

from ingots.puer import Slot
from opentelemetry.sdk.metrics.export import InMemoryMetricReader, MetricReader
from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)

from ingot_otel.otel import (
    OTelMetricsExporter,
    OTelTracesExporter,
    OTelUnit,
)

import tests
from .otlp_fixtures import (
    DURATION,
    ROOT,
    SOLD,
    Receiver,
    ShopUnit,
    get_free_port,
    get_project_cls,
    run_project,
)
from .otlp_shop import PONG

ENDPOINT = "OTEL_EXPORTER_OTLP_ENDPOINT"
HEADERS = "OTEL_EXPORTER_OTLP_HEADERS"
PASSED = "TEST_OTLP_ENDPOINT"
ROOT_DIR = pathlib.Path(tests.__file__).parent.parent


class OtlpContract(unittest.IsolatedAsyncioTestCase):
    """The base of the test cases of a unit; it has no test of a transport."""

    kind: t.ClassVar[str]  # ``grpc`` or ``http``: the argument of the command
    unit_cls: t.ClassVar[type[OTelUnit]]
    receiver_cls: t.ClassVar[type[Receiver]]
    metrics_exporter_cls: t.ClassVar[type[OTelMetricsExporter]]
    traces_exporter_cls: t.ClassVar[type[OTelTracesExporter]]

    @t.override
    def setUp(self) -> None:
        # a proxy of the host would take the calls to 127.0.0.1 for its own
        self.enterContext(
            mock.patch.dict(
                os.environ, {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
            )
        )

    async def ping(self, unit_cls: type[OTelUnit]) -> None:
        async def work(project: t.Any) -> None:
            shop: ShopUnit = project.shop
            metadata = project.operations.create_metadata(caller=ROOT)
            self.assertEqual(
                await project.operations.run(shop.op_ping, None, metadata), PONG
            )

        await run_project(get_project_cls(unit_cls), work)

    async def test_an_operation_run_reaches_the_receiver_as_the_project_shuts_down(
        self,
    ) -> None:
        with self.receiver_cls().serve() as receiver:
            with mock.patch.dict(os.environ, {ENDPOINT: receiver.endpoint}):
                await self.ping(self.unit_cls)

            points = receiver.get_points(DURATION)
            self.assertEqual(len(points), 1)
            self.assertEqual(points[0].attrs["ingots.operation.name"], "shop.op_ping")
            self.assertEqual(points[0].value, 1)
            self.assertEqual(receiver.get_span_names(), ["shop.op_ping"])

    async def test_a_counter_of_a_unit_reaches_it_with_its_attributes(self) -> None:
        with self.receiver_cls().serve() as receiver:
            with mock.patch.dict(os.environ, {ENDPOINT: receiver.endpoint}):

                async def work(project: t.Any) -> None:
                    metadata = project.operations.create_metadata(caller=ROOT)
                    shop: ShopUnit = project.shop
                    await project.operations.run(shop.op_sell, None, metadata)
                    await project.operations.run(shop.op_sell, None, metadata)

                await run_project(get_project_cls(self.unit_cls), work)

            points = receiver.get_points(SOLD)
            self.assertEqual(len(points), 1)
            self.assertEqual(points[0].attrs, {"method": "card"})
            self.assertEqual(points[0].value, 2)

    async def test_the_address_is_that_of_the_standard_variable(self) -> None:
        with (
            self.receiver_cls().serve() as other,
            self.receiver_cls().serve() as chosen,
        ):
            self.assertNotEqual(other.port, chosen.port)
            with mock.patch.dict(os.environ, {ENDPOINT: chosen.endpoint}):
                await self.ping(self.unit_cls)

            self.assertEqual(len(chosen.get_points(DURATION)), 1)
            self.assertEqual(other.get_points(DURATION), [])
            self.assertEqual(other.get_span_names(), [])

    async def check_both_told(
        self,
        reader: InMemoryMetricReader,
        exporter: InMemorySpanExporter,
        unit_cls: type[OTelUnit],
    ) -> None:
        with self.receiver_cls().serve() as receiver:
            with mock.patch.dict(os.environ, {ENDPOINT: receiver.endpoint}):

                async def work(project: t.Any) -> None:
                    metadata = project.operations.create_metadata(caller=ROOT)
                    await project.operations.run(project.shop.op_ping, None, metadata)
                    # its own processor tells at once, before the shutdown
                    self.assertEqual(
                        [s.name for s in exporter.get_finished_spans()],
                        ["shop.op_ping"],
                    )
                    self.assertEqual(receiver.get_span_names(), [])
                    data = reader.get_metrics_data()
                    names = [
                        metric.name
                        for resource in (data.resource_metrics if data else ())
                        for scope in resource.scope_metrics
                        for metric in scope.metrics
                    ]
                    self.assertEqual(names, [DURATION])

                await run_project(get_project_cls(unit_cls), work)

            self.assertEqual(len(receiver.get_points(DURATION)), 1)
            self.assertEqual(receiver.get_span_names(), ["shop.op_ping"])

    async def test_a_subclass_with_its_own_reader_and_processor_tells_both(
        self,
    ) -> None:
        reader = InMemoryMetricReader()
        exporter = InMemorySpanExporter()
        unit_cls = self.unit_cls

        class SubUnit(unit_cls):  # type: ignore[valid-type,misc]
            @t.override
            def _iter_metric_readers(self) -> Iterable[MetricReader]:
                yield from super()._iter_metric_readers()
                yield reader

            @t.override
            def _iter_span_processors(self) -> Iterable[SpanProcessor]:
                yield from super()._iter_span_processors()
                yield SimpleSpanProcessor(exporter)

        await self.check_both_told(reader, exporter, SubUnit)

    async def test_joined_with_another_subclass_of_the_unit_both_tell(self) -> None:
        reader = InMemoryMetricReader()
        exporter = InMemorySpanExporter()

        class OwnUnit(OTelUnit):
            @t.override
            def _iter_metric_readers(self) -> Iterable[MetricReader]:
                yield from super()._iter_metric_readers()
                yield reader

            @t.override
            def _iter_span_processors(self) -> Iterable[SpanProcessor]:
                yield from super()._iter_span_processors()
                yield SimpleSpanProcessor(exporter)

        # the hooks of the unit of OTLP come first, the chain going through
        # super() to those of OwnUnit
        class AppUnit(self.unit_cls, OwnUnit):  # type: ignore[name-defined,misc]
            pass

        await self.check_both_told(reader, exporter, AppUnit)

    async def test_the_interval_is_that_of_the_standard_variable(self) -> None:
        with self.receiver_cls().serve() as receiver:
            env = {ENDPOINT: receiver.endpoint, "OTEL_METRIC_EXPORT_INTERVAL": "100"}
            with mock.patch.dict(os.environ, env):

                async def work(project: t.Any) -> None:
                    metadata = project.operations.create_metadata(caller=ROOT)
                    await project.operations.run(project.shop.op_ping, None, metadata)
                    # the default is a minute: a point here is the variable's doing
                    deadline = time.monotonic() + 10
                    while not receiver.get_points(DURATION):
                        self.assertLess(time.monotonic(), deadline, "no point sent")
                        await asyncio.sleep(0.05)

                await run_project(get_project_cls(self.unit_cls), work)

    async def test_the_headers_are_those_of_the_standard_variable(self) -> None:
        with self.receiver_cls().serve() as receiver:
            env = {ENDPOINT: receiver.endpoint, HEADERS: "x-test=yes"}
            with mock.patch.dict(os.environ, env):
                await self.ping(self.unit_cls)

            self.assertTrue(receiver.metric_headers)
            self.assertTrue(receiver.trace_headers)
            for headers in (*receiver.metric_headers, *receiver.trace_headers):
                self.assertEqual(headers.get("x-test"), "yes")

    def run_command(
        self, kind: str, endpoint: str
    ) -> tuple[subprocess.CompletedProcess[str], float]:
        """``shop ping`` in a process of its own, with the time it took."""
        # the package of the tests strips the OTEL_* variables of the process
        # that imports it: the process of the command sets its own from this
        env = {**os.environ, PASSED: endpoint, "APP_IS_PRINT_CONFIGS": "off"}
        started = time.monotonic()
        done = subprocess.run(
            [sys.executable, "-m", "tests.contrib.otlp.process_command", kind]
            + ["shop", "ping"],
            cwd=ROOT_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        return done, time.monotonic() - started

    def test_a_command_sends_both_before_its_process_ends(self) -> None:
        with self.receiver_cls().serve() as receiver:
            done, _ = self.run_command(self.kind, receiver.endpoint)

            self.assertEqual(done.returncode, 0, done.stderr)
            points = receiver.get_points(DURATION)
            self.assertEqual(len(points), 1)
            self.assertEqual(points[0].attrs["ingots.operation.name"], "shop.op_ping")
            self.assertEqual(receiver.get_span_names(), ["shop.op_ping"])

    def test_with_the_receiver_away_the_command_ends_in_time_and_logs_it(
        self,
    ) -> None:
        plain, baseline = self.run_command(
            "plain", f"http://127.0.0.1:{get_free_port()}"
        )
        self.assertEqual(plain.returncode, 0, plain.stderr)

        done, took = self.run_command(self.kind, f"http://127.0.0.1:{get_free_port()}")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn("WARNING", done.stderr, "the failure is logged")
        self.assertNotIn("WARNING", plain.stderr)
        # the timeout of the shutdown after the start of a process and its
        # work, a second for the noise of the host
        self.assertLess(took, baseline + OTelUnit.SHUTDOWN_TIMEOUT + 1.0)

    async def test_a_subclass_replacing_the_metrics_exporter_alone_sends_the_spans(
        self,
    ) -> None:
        class AppUnit(self.unit_cls):  # type: ignore[name-defined,misc]
            metrics_exporter = Slot(OTelMetricsExporter)

        with self.receiver_cls().serve() as receiver:
            with mock.patch.dict(os.environ, {ENDPOINT: receiver.endpoint}):
                await self.ping(AppUnit)

            self.assertEqual(receiver.get_span_names(), ["shop.op_ping"])
            self.assertEqual(receiver.metrics, [])

    async def test_a_subclass_replacing_the_traces_exporter_alone_sends_the_metrics(
        self,
    ) -> None:
        class AppUnit(self.unit_cls):  # type: ignore[name-defined,misc]
            traces_exporter = Slot(OTelTracesExporter)

        with self.receiver_cls().serve() as receiver:
            with mock.patch.dict(os.environ, {ENDPOINT: receiver.endpoint}):
                await self.ping(AppUnit)

            self.assertEqual(len(receiver.get_points(DURATION)), 1)
            self.assertEqual(receiver.traces, [])

    async def test_exporters_of_an_application_extending_those_of_otlp_tell_both(
        self,
    ) -> None:
        reader = InMemoryMetricReader()
        exporter = InMemorySpanExporter()

        metrics_base = self.metrics_exporter_cls
        traces_base = self.traces_exporter_cls

        class MetricsExporter(metrics_base):  # type: ignore[valid-type,misc]
            @t.override
            def _iter_readers(self) -> Iterable[MetricReader]:
                yield from super()._iter_readers()
                yield reader

        class TracesExporter(traces_base):  # type: ignore[valid-type,misc]
            @t.override
            def _iter_processors(self) -> Iterable[SpanProcessor]:
                yield from super()._iter_processors()
                yield SimpleSpanProcessor(exporter)

        class AppUnit(self.unit_cls):  # type: ignore[name-defined,misc]
            metrics_exporter = Slot(MetricsExporter)
            traces_exporter = Slot(TracesExporter)

        await self.check_both_told(reader, exporter, AppUnit)
