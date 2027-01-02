"""
The projects of a test with the exporter of Prometheus and its server, and
a client of the server: by ``http.client``, with no proxy of the host.
"""

import http.client
import os
import re
import typing as t
from unittest import mock

from ingots.puer import Slot

from ingot_otel import OTelProject, OTelUnit
from ingot_otel.contrib.prometheus import OTelPrometheusExporter, OTelPrometheusServer

from .otlp.otlp_fixtures import ROOT, ShopUnit

HOST = "OTEL_EXPORTER_PROMETHEUS_HOST"
PORT = "OTEL_EXPORTER_PROMETHEUS_PORT"
DURATION = "ingots_operation_duration_seconds_count"
SOLD = "shop_sold_total"


class PullOTelUnit(OTelUnit):
    metrics_exporter = Slot(OTelPrometheusExporter)


def get_project_cls(otel_cls: type[OTelUnit] = PullOTelUnit) -> type[OTelProject]:
    class PullProject(OTelProject):
        otel = Slot(otel_cls)
        shop = Slot(ShopUnit)
        prometheus = Slot(OTelPrometheusServer)

    return PullProject


def patch_env(**values: str | None) -> t.ContextManager[t.Any]:
    """The variables set, those given ``None`` removed."""
    env = {k: v for k, v in values.items() if v is not None}
    patch = mock.patch.dict(os.environ, env)
    for name, value in values.items():
        if value is None:
            os.environ.pop(name, None)
    return patch


async def sell(project: t.Any, times: int = 1) -> None:
    metadata = project.operations.create_metadata(caller=ROOT)
    for _ in range(times):
        await project.operations.run(project.shop.op_sell, None, metadata)


def fetch(
    port: int,
    path: str = "/metrics",
    host: str = "127.0.0.1",
    method: str = "GET",
) -> tuple[int, str]:
    """The status and the body of a request to the server."""
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        connection.request(method, path)
        response = connection.getresponse()
        return response.status, response.read().decode()
    finally:
        connection.close()


def get_values(body: str, name: str) -> list[float]:
    """The values of the lines of the series ``name`` of an exposition."""
    pattern = re.compile(rf"^{re.escape(name)}(?:\{{.*\}})? (\S+)$", re.M)
    return [float(value) for value in pattern.findall(body)]
