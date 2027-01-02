"""
Receivers of OTLP on a port of 127.0.0.1 the system chose, and what a test
reads of what they got; the projects of a test with the unit of OTLP asked
for, and a run of one of them.
"""

import contextlib
import gzip
import http.server
import socket
import threading
import typing as t
from collections.abc import Iterator
from concurrent import futures

import grpc  # type: ignore[import-untyped]
from google.protobuf.message import Message  # type: ignore[import-untyped]
from ingots.defaults import Project
from ingots.defaults.cli import ProjectCliArgs
from ingots.defaults.operations import (
    BaseOperation,
    Caller,
    OperationMetadata,
    Permissions,
)
from ingots.puer import Factory, Slot
from ingots.testing import FIXTURE_CONFIGS
from opentelemetry.proto.collector.metrics.v1 import (
    metrics_service_pb2,
    metrics_service_pb2_grpc,
)
from opentelemetry.proto.collector.trace.v1 import (
    trace_service_pb2,
    trace_service_pb2_grpc,
)
from opentelemetry.proto.common.v1.common_pb2 import AnyValue, KeyValue

from ingot_otel import OTelCounterSlot, OTelProject
from ingot_otel.otel import OTelUnit

from .otlp_shop import Method, PlainShopUnit, SoldAttrs

DURATION = "ingots.operation.duration"
SOLD = "shop.sold"
ROOT: t.Final = Caller(uid="root", is_root=True)


def get_free_port() -> int:
    """A port nobody listens on: taken, then let go."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def get_value(value: AnyValue) -> object:
    kind = value.WhichOneof("value")
    assert kind is not None
    return getattr(value, kind)


def get_attrs(pairs: t.Iterable[KeyValue]) -> dict[str, object]:
    return {pair.key: get_value(pair.value) for pair in pairs}


class Point(t.NamedTuple):
    name: str
    attrs: dict[str, object]
    value: int  # the value of a sum, the count of a histogram


class Receiver:
    """Keeps what it got, as the messages of OTLP; a subclass serves them."""

    def __init__(self) -> None:
        self.metrics: list[metrics_service_pb2.ExportMetricsServiceRequest] = []
        self.traces: list[trace_service_pb2.ExportTraceServiceRequest] = []
        self.port = 0
        # the headers, or the metadata of gRPC, of each call, names in lower case
        self.metric_headers: list[dict[str, str]] = []
        self.trace_headers: list[dict[str, str]] = []

    @property
    def endpoint(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def get_points(self, name: str) -> list[Point]:
        points = []
        for request in self.metrics:
            for resource in request.resource_metrics:
                for scope in resource.scope_metrics:
                    for metric in scope.metrics:
                        if metric.name != name:
                            continue
                        if metric.WhichOneof("data") == "histogram":
                            for h in metric.histogram.data_points:
                                points.append(
                                    Point(name, get_attrs(h.attributes), h.count)
                                )
                        else:
                            for n in metric.sum.data_points:
                                points.append(
                                    Point(name, get_attrs(n.attributes), n.as_int)
                                )
        return points

    def get_span_names(self) -> list[str]:
        return [
            span.name
            for request in self.traces
            for resource in request.resource_spans
            for scope in resource.scope_spans
            for span in scope.spans
        ]

    @contextlib.contextmanager
    def serve(self) -> Iterator["Receiver"]:
        raise NotImplementedError


class GrpcReceiver(Receiver):
    @contextlib.contextmanager
    @t.override
    def serve(self) -> Iterator[Receiver]:
        receiver = self

        class Metrics(metrics_service_pb2_grpc.MetricsServiceServicer):
            @t.override
            def Export(self, request: t.Any, context: t.Any) -> t.Any:
                receiver.metrics.append(request)
                receiver.metric_headers.append(dict(context.invocation_metadata()))
                return metrics_service_pb2.ExportMetricsServiceResponse()

        class Traces(trace_service_pb2_grpc.TraceServiceServicer):
            @t.override
            def Export(self, request: t.Any, context: t.Any) -> t.Any:
                receiver.traces.append(request)
                receiver.trace_headers.append(dict(context.invocation_metadata()))
                return trace_service_pb2.ExportTraceServiceResponse()

        server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
        add_metrics = metrics_service_pb2_grpc.add_MetricsServiceServicer_to_server
        add_traces = trace_service_pb2_grpc.add_TraceServiceServicer_to_server
        add_metrics(Metrics(), server)  # type: ignore[no-untyped-call]
        add_traces(Traces(), server)  # type: ignore[no-untyped-call]
        self.port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        try:
            yield self
        finally:
            server.stop(grace=None).wait()


class HttpReceiver(Receiver):
    @contextlib.contextmanager
    @t.override
    def serve(self) -> Iterator[Receiver]:
        receiver = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                if self.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                headers = {key.lower(): value for key, value in self.headers.items()}
                reply: Message
                if self.path == "/v1/metrics":
                    request = metrics_service_pb2.ExportMetricsServiceRequest()
                    request.ParseFromString(body)
                    receiver.metrics.append(request)
                    receiver.metric_headers.append(headers)
                    reply = metrics_service_pb2.ExportMetricsServiceResponse()
                elif self.path == "/v1/traces":
                    traces = trace_service_pb2.ExportTraceServiceRequest()
                    traces.ParseFromString(body)
                    receiver.traces.append(traces)
                    receiver.trace_headers.append(headers)
                    reply = trace_service_pb2.ExportTraceServiceResponse()
                else:
                    self.send_error(404)
                    return
                data = reply.SerializeToString()
                self.send_response(200)
                self.send_header("Content-Type", "application/x-protobuf")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            @t.override
            def log_message(self, format: str, *args: t.Any) -> None:
                return None

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield self
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


class SellOperation(BaseOperation[None, None]):
    parent: "ShopUnit"

    @t.override
    def _get_permissions(self) -> Permissions:
        return Permissions()

    @t.override
    async def _run(self, parameters: None, metadata: OperationMetadata) -> None:
        self.parent.mt_sold.add(1, SoldAttrs(method=Method.CARD))


class ShopUnit(PlainShopUnit):
    """Its operation counts, as the metric of a unit does."""

    op_sell = Factory(SellOperation)
    mt_sold = OTelCounterSlot(SOLD, SoldAttrs)


def get_project_cls(otel_cls: type[OTelUnit]) -> type[OTelProject]:
    class ShopProject(OTelProject):
        otel = Slot(otel_cls)
        shop = Slot(ShopUnit)

    return ShopProject


async def run_project(
    project_cls: type[Project],
    work: t.Callable[[t.Any], t.Awaitable[None]],
) -> None:
    """Configures the project, does ``work`` with it, shuts it down."""
    project = project_cls()
    project.cli._cli_set_args(ProjectCliArgs(configs=tuple(FIXTURE_CONFIGS.items())))
    await project._configure()
    try:
        await work(project)
    finally:
        await project._do_shut_down()
