"""The unit of OTLP by HTTP."""

from ingot_otel.contrib.otlp.http import (
    OTelOtlpHttpMetricsExporter,
    OTelOtlpHttpTracesExporter,
    OTelOtlpHttpUnit,
)

from . import otlp_contract
from .otlp_fixtures import HttpReceiver


class HttpUnitTestCase(otlp_contract.OtlpContract):
    kind = "http"
    unit_cls = OTelOtlpHttpUnit
    receiver_cls = HttpReceiver
    metrics_exporter_cls = OTelOtlpHttpMetricsExporter
    traces_exporter_cls = OTelOtlpHttpTracesExporter
