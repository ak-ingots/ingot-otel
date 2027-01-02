"""The unit of OTLP by gRPC."""

from ingot_otel.contrib.otlp.grpc import (
    OTelOtlpGrpcMetricsExporter,
    OTelOtlpGrpcTracesExporter,
    OTelOtlpGrpcUnit,
)

from . import otlp_contract
from .otlp_fixtures import GrpcReceiver


class GrpcUnitTestCase(otlp_contract.OtlpContract):
    kind = "grpc"
    unit_cls = OTelOtlpGrpcUnit
    receiver_cls = GrpcReceiver
    metrics_exporter_cls = OTelOtlpGrpcMetricsExporter
    traces_exporter_cls = OTelOtlpGrpcTracesExporter
