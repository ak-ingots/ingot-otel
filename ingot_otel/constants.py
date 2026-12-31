"""The names the addon tells its telemetry under, a contract with dashboards."""

__all__ = (
    "OPERATION_CLASS",
    "OPERATION_DURATION",
    "OPERATION_NAME",
    "OPERATION_OUTCOME",
    "RUN_UID",
    "SCOPE",
    "OTelOutcome",
)

import enum
import typing as t

SCOPE: t.Final = "ingots"

OPERATION_DURATION: t.Final = "ingots.operation.duration"

OPERATION_NAME: t.Final = "ingots.operation.name"
OPERATION_CLASS: t.Final = "ingots.operation.class"
OPERATION_OUTCOME: t.Final = "ingots.operation.outcome"
RUN_UID: t.Final = "ingots.run.uid"


class OTelOutcome(enum.StrEnum):
    """How a run of an operation ended."""

    OK = "ok"
    FAILED = "failed"
    REFUSED = "refused"
    CANCELLED = "cancelled"
