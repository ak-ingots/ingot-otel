"""The unit of OpenTelemetry: the providers of the project."""

__all__ = ("OTelMetricsExporter", "OTelTracesExporter", "OTelUnit")

import asyncio
import contextlib
import logging
import threading
import typing as t
from collections.abc import Callable, Iterable

from ingots.puer import Component, Slot, Unit
from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import MetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.semconv.attributes.service_attributes import SERVICE_NAME

from ..constants import OPERATION_DURATION, SCOPE
from .exporters import OTelMetricsExporter, OTelTracesExporter

if t.TYPE_CHECKING:
    from ..project import OTelProject

logger = logging.getLogger(__name__)

# Those of the SDK by default are for milliseconds: in seconds nearly every
# operation would fall into one of them.
_DURATION_BUCKETS: t.Final = (
    *(0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5),
    *(1.0, 2.5, 5.0, 10.0),
)


class OTelUnit(Unit, Component):
    """
    Owns the providers of OpenTelemetry of the project, set as those of the
    process too, for the libraries on the API. A project tells its telemetry
    by :attr:`tracer` and :attr:`meter`. Where the metrics and the traces go
    is told by :attr:`metrics_exporter` and :attr:`traces_exporter`, each
    replaced alone: nowhere by default. Shuts down last, so that what the
    others tell as they shut down is exported.
    """

    SHUTDOWN_ORDER = 9
    SHUTDOWN_TIMEOUT: t.ClassVar[float] = 5.0

    metrics_exporter = Slot(OTelMetricsExporter)
    traces_exporter = Slot(OTelTracesExporter)

    project: "OTelProject"
    tracer: trace.Tracer
    meter: metrics.Meter
    operation_duration: metrics.Histogram

    @t.override
    async def _configure(self) -> None:
        name = self.project.settings.configs.OTEL_SERVICE_NAME
        resource = Resource.create({SERVICE_NAME: name} if name else {})
        readers = list(self._iter_metric_readers())
        # The unit shuts them down: at the exit of the process they would shut
        # down once more, a processor blocked holding it.
        self._meters = MeterProvider(readers, resource=resource, shutdown_on_exit=False)
        self._tracers = TracerProvider(resource=resource, shutdown_on_exit=False)
        for processor in self._iter_span_processors():
            self._tracers.add_span_processor(processor)
        self.tracer = self._tracers.get_tracer(SCOPE)
        self.meter = self._meters.get_meter(SCOPE)
        self.operation_duration = self.meter.create_histogram(
            OPERATION_DURATION,
            unit="s",
            explicit_bucket_boundaries_advisory=_DURATION_BUCKETS,
        )
        # The API accepts them once per process: a second project is ignored
        # there, and measures by its own.
        metrics.set_meter_provider(self._meters)
        trace.set_tracer_provider(self._tracers)

    @t.override
    async def _shut_down(self) -> None:
        # The last export blocks on the network: it goes in daemon threads, so
        # that a collector away holds neither the shutdown nor the process exit.
        loop = asyncio.get_running_loop()
        closing = [
            self._start_closing(loop, close)
            for close in (self._tracers.shutdown, self._meters.shutdown)
        ]
        _, late = await asyncio.wait(closing, timeout=self.SHUTDOWN_TIMEOUT)
        if late:
            logger.warning("%s: the last export took too long, dropped", self.full_name)

    def _start_closing(
        self, loop: asyncio.AbstractEventLoop, close: Callable[[], None]
    ) -> asyncio.Future[None]:
        done = loop.create_future()

        def run() -> None:
            try:
                close()
            except Exception:
                logger.warning(
                    "%s: a provider not closed", self.full_name, exc_info=True
                )
            with contextlib.suppress(RuntimeError):  # the loop is closed by then
                loop.call_soon_threadsafe(done.set_result, None)

        threading.Thread(target=run, daemon=True, name="otel-shutdown").start()
        return done

    def _iter_metric_readers(self) -> Iterable[MetricReader]:
        yield from self.metrics_exporter._iter_readers()

    def _iter_span_processors(self) -> Iterable[SpanProcessor]:
        yield from self.traces_exporter._iter_processors()
