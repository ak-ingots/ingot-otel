"""
ingot-otel: OpenTelemetry for Ingots applications, their operations measured
and traced, the metrics of their units. An application inherits from
:class:`OTelProject`, or joins the units of the addon, ``settings``,
``logging``, ``operations`` and ``otel``, with those of its other addons.
"""

__all__ = (
    "OTelBounded",
    "OTelBucketsConfig",
    "OTelCounterSlot",
    "OTelHistogramSlot",
    "OTelOperation",
    "OTelOperationsRunner",
    "OTelOperationsUnit",
    "OTelProject",
    "OTelUnit",
)

from .attrs import OTelBounded
from .metrics import OTelCounterSlot, OTelHistogramSlot
from .operations import OTelOperation, OTelOperationsRunner, OTelOperationsUnit
from .otel import OTelUnit
from .project import OTelProject
from .settings import OTelBucketsConfig
