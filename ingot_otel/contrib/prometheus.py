"""
The metrics pulled by Prometheus, of the extra ``prometheus``: the exporter
holding them and a server of their own giving them.
"""

__all__ = ("OTelPrometheusExporter", "OTelPrometheusServer")

import asyncio
import logging
import os
import typing as t
from collections.abc import Iterable

from ingots.puer import Component, UserError
from opentelemetry.exporter.prometheus import PrometheusMetricReader
from opentelemetry.sdk.environment_variables import (
    OTEL_EXPORTER_PROMETHEUS_HOST,
    OTEL_EXPORTER_PROMETHEUS_PORT,
)
from opentelemetry.sdk.metrics.export import MetricReader
from prometheus_client import CollectorRegistry, start_http_server

from ingot_otel.otel import OTelMetricsExporter

if t.TYPE_CHECKING:
    from wsgiref.simple_server import WSGIServer

    from ingot_otel.project import OTelProject

logger = logging.getLogger(__name__)


class OTelPrometheusExporter(OTelMetricsExporter):
    """
    Keeps the metrics in :attr:`registry` until they are asked for, and opens
    nothing: :class:`OTelPrometheusServer` gives them on a port of their own,
    or an application by a route of its web server. Of one process: another
    worker counts its own.
    """

    @classmethod
    def get_from(cls, project: "OTelProject") -> t.Self:
        """
        The exporter of the project.

        :raises TypeError: its metrics go elsewhere.
        """
        exporter = project.otel.metrics_exporter
        if not isinstance(exporter, cls):
            raise TypeError(
                f"{exporter.full_name}: {type(exporter).__qualname__} is no "
                f"{cls.__qualname__}, there is nothing to give Prometheus"
            )
        return exporter

    def __init__(self) -> None:
        super().__init__()
        # not that of the process: two projects would share it
        self.registry = CollectorRegistry()

    @t.override
    def _iter_readers(self) -> Iterable[MetricReader]:
        yield from super()._iter_readers()
        yield PrometheusMetricReader(registry=self.registry)


class OTelPrometheusServer(Component):
    """
    Gives the metrics of :class:`OTelPrometheusExporter` by HTTP, in a thread
    of its own, at ``OTEL_EXPORTER_PROMETHEUS_HOST`` and
    ``OTEL_EXPORTER_PROMETHEUS_PORT``, by default ``localhost:9464``. A
    project places it in a slot, and runs it as its other servers.
    """

    # after the other servers, before the unit of OpenTelemetry
    SHUTDOWN_ORDER = 8

    project: "OTelProject"
    _server: "WSGIServer"

    @property
    def port(self) -> int:
        """The port it listens on, once configured: of 0, that of the system."""
        return self._server.server_port

    @t.override
    async def _configure(self) -> None:
        registry = OTelPrometheusExporter.get_from(self.project).registry
        host, port = self._get_host(), self._get_port()
        self._server, _ = start_http_server(port, host, registry)
        logger.info("%s: serving on %s:%s", self.full_name, host, self.port)

    @t.override
    async def _shut_down(self) -> None:
        await asyncio.to_thread(self._server.shutdown)  # waits for its loop
        self._server.server_close()

    def _get_host(self) -> str:
        return os.environ.get(OTEL_EXPORTER_PROMETHEUS_HOST) or "localhost"

    def _get_port(self) -> int:
        value = os.environ.get(OTEL_EXPORTER_PROMETHEUS_PORT) or "9464"
        try:
            port = int(value)
        except ValueError:
            port = -1
        if not 0 <= port <= 65535:
            raise UserError(f"{OTEL_EXPORTER_PROMETHEUS_PORT}: {value!r} is not a port")
        return port
