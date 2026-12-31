"""
ingot-otel: OpenTelemetry for Ingots applications, their operations measured
and traced. An application inherits from :class:`OTelProject`, or joins the
units of the addon, ``settings``, ``logging``, ``operations`` and ``otel``,
with those of its other addons.
"""

__all__ = (
    "OTelOperation",
    "OTelOperationsRunner",
    "OTelOperationsUnit",
    "OTelProject",
    "OTelUnit",
)

from .operations import OTelOperation, OTelOperationsRunner, OTelOperationsUnit
from .otel import OTelUnit
from .project import OTelProject
