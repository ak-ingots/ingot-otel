"""
A shop whose operations a test measures: paying, with its stock, the groups
of its operations, an event with its subscribers, and the projects of the
addon joined with it, in either order of the bases.

The names told to OpenTelemetry are written here as the contract they are,
never read from the code under test.
"""

import asyncio
import logging
import typing as t
from collections.abc import Iterable
from dataclasses import dataclass

from ingots.defaults import Project
from ingots.defaults.logging.context import LogContextFilter, get_log_context
from ingots.defaults.operations import (
    BaseOperation,
    Caller,
    OperationMetadata,
    OperationsOwner,
    PermissionFlags,
    Permissions,
    PermissionsChecker,
    PermissionsSlot,
)
from ingots.puer import Component, Factories, Factory, Slot, Unit
from opentelemetry import trace
from opentelemetry.sdk.metrics.export import HistogramDataPoint
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.semconv.attributes.error_attributes import ERROR_TYPE

from ingot_otel import OTelProject
from ingot_otel.operations import OTelOperationsUnit

from ..otel.otel_fixtures import ObservedOTelUnit

DURATION = "ingots.operation.duration"
NAME = "ingots.operation.name"
CLASS = "ingots.operation.class"
OUTCOME = "ingots.operation.outcome"
RUN_UID = "ingots.run.uid"
ERROR = ERROR_TYPE

SECRET = "card 4111 1111 1111 1111"
"""What an error says: the data of a user, never told."""

PONG: t.Final = ("pong",)
"""What ping gives: the very object must reach the caller."""


@dataclass(frozen=True)
class PayParameters:
    amount: int


@dataclass(frozen=True)
class Paid:
    amount: int


class ShopErrors:
    class InsufficientFunds(Exception):
        pass


InsufficientFunds = ShopErrors.InsufficientFunds


class LimitExceeded(Exception):
    pass


class PayOperation(BaseOperation[PayParameters, int]):
    parent: "ShopUnit"

    @t.override
    def _get_permissions(self) -> Permissions:
        permissions = self.parent.permissions
        return permissions(permissions.flags.PAY)

    @t.override
    async def _run(self, parameters: PayParameters, metadata: OperationMetadata) -> int:
        if parameters.amount > 100:
            raise InsufficientFunds(SECRET, parameters.amount)
        return parameters.amount


class LimitOperation(BaseOperation[PayParameters, int]):
    parent: "ShopUnit"

    @t.override
    def _get_permissions(self) -> Permissions:
        permissions = self.parent.stock.permissions
        return permissions(permissions.flags.READ)

    @t.override
    async def _run(self, parameters: PayParameters, metadata: OperationMetadata) -> int:
        if parameters.amount > 50:
            raise LimitExceeded(SECRET, parameters.amount)
        return 50 - parameters.amount


class OpenOperation[ParametersType, ResultType](
    BaseOperation[ParametersType, ResultType]
):
    """An operation anyone may run."""

    project: "ShopProject"

    @t.override
    def _get_permissions(self) -> Permissions:
        return Permissions()


class PingOperation(OpenOperation[None, tuple[str]]):
    @t.override
    async def _run(self, parameters: None, metadata: OperationMetadata) -> tuple[str]:
        return PONG


class Namespace:
    """Its operation has a qualified name that its ``__name__`` loses."""

    class NestedOperation(OpenOperation[None, None]):
        @t.override
        async def _run(self, parameters: None, metadata: OperationMetadata) -> None:
            return None


class BrokenOperation(OpenOperation[None, int]):
    error = ConnectionError(SECRET)

    @t.override
    async def _run(self, parameters: None, metadata: OperationMetadata) -> int:
        raise self.error


class SleepOperation(OpenOperation[float, None]):
    @t.override
    async def _run(self, parameters: float, metadata: OperationMetadata) -> None:
        await asyncio.sleep(parameters)


class FailAfterOperation(OpenOperation[float, None]):
    """Takes its time, then fails."""

    @t.override
    async def _run(self, parameters: float, metadata: OperationMetadata) -> None:
        await asyncio.sleep(parameters)
        raise ConnectionError(SECRET)


class NoPermissionsOperation(BaseOperation[None, None]):
    """Its check fails, other than by a refusal."""

    @t.override
    def _get_permissions(self) -> Permissions:
        raise LookupError("no unit of the permissions")

    @t.override
    async def _run(self, parameters: None, metadata: OperationMetadata) -> None:
        return None


class CheckoutOperation(OpenOperation[tuple[PayParameters, ...], list[int]]):
    """Runs pay for each payment, as its caller."""

    @t.override
    async def _run(
        self, parameters: tuple[PayParameters, ...], metadata: OperationMetadata
    ) -> list[int]:
        operations = self.project.operations
        return [
            await operations.run(self.project.shop.pay, payment, metadata)
            for payment in parameters
        ]


class ChecksOperation(OpenOperation[PayParameters, None]):
    """Runs the group ``checks`` as a whole."""

    @t.override
    async def _run(
        self, parameters: PayParameters, metadata: OperationMetadata
    ) -> None:
        await self.project.operations.run_all_in_group(
            self.project.shop.checks, parameters, metadata
        )


class PublishOperation(OpenOperation[Paid, None]):
    """Publishes the event paid, the last thing it does."""

    @t.override
    async def _run(self, parameters: Paid, metadata: OperationMetadata) -> None:
        self.project.events.publish(self.project.shop.ev_paid, parameters, metadata)


@dataclass(frozen=True)
class Probe:
    """What an operation saw while it ran."""

    context: dict[str, object]
    trace_id: str


class ProbeOperation(OpenOperation[None, Probe]):
    """Logs, and tells the log context and the trace it ran in."""

    @t.override
    async def _run(self, parameters: None, metadata: OperationMetadata) -> Probe:
        logging.getLogger(__name__).info("probing")
        span_context = trace.get_current_span().get_span_context()
        return Probe(dict(get_log_context()), format(span_context.trace_id, "032x"))


class ReceiptOperation(OpenOperation[Paid, None]):
    @t.override
    async def _run(self, parameters: Paid, metadata: OperationMetadata) -> None:
        return None


class AuditOperation(BaseOperation[Paid, None]):
    """Of the staff alone."""

    parent: "ShopUnit"

    @t.override
    def _get_permissions(self) -> Permissions:
        permissions = self.parent.permissions
        return permissions(permissions.flags.AUDIT)

    @t.override
    async def _run(self, parameters: Paid, metadata: OperationMetadata) -> None:
        return None


class StockUnit(OperationsOwner, Unit):
    class Flags(PermissionFlags):
        READ = 1 << 0

    permissions = PermissionsSlot(Flags)


class ShopUnit(OperationsOwner, Unit):
    class Flags(PermissionFlags):
        PAY = 1 << 0
        AUDIT = 1 << 1

    permissions = PermissionsSlot(Flags)

    stock = Slot(StockUnit)

    pay = Factory(PayOperation)
    ping = Factory(PingOperation)
    nested = Factory(Namespace.NestedOperation)
    broken = Factory(BrokenOperation)
    sleep = Factory(SleepOperation)
    fail_after = Factory(FailAfterOperation)
    no_permissions = Factory(NoPermissionsOperation)
    checkout = Factory(CheckoutOperation)
    run_checks = Factory(ChecksOperation)
    publish = Factory(PublishOperation)
    probe = Factory(ProbeOperation)

    checks = Factories[BaseOperation[PayParameters, t.Any]](
        PayOperation, LimitOperation
    )
    ev_paid = Factories[BaseOperation[Paid, None]](ReceiptOperation, AuditOperation)


class ShopProject(Project):
    """What an addon that knows nothing of OpenTelemetry gives."""

    shop = Slot(ShopUnit)


class OTelShopProject(OTelProject, ShopProject):
    otel = Slot(ObservedOTelUnit)


class ShopOTelProject(ShopProject, OTelProject):
    otel = Slot(ObservedOTelUnit)


class PlainOTelShopProject(OTelProject, ShopProject):
    """The unit as it is: no reader, no processor."""


class Observed(t.Protocol):
    """A project whose unit of OpenTelemetry is the one of a test."""

    @property
    def otel(self) -> ObservedOTelUnit: ...


class WordsUnit(Unit, Component):
    """Tells an operation as it shuts down, before the unit of OpenTelemetry."""

    project: "WordsProject"

    @t.override
    async def _shut_down(self) -> None:
        metadata = self.project.operations.create_metadata(caller=ROOT)
        await self.project.operations.run(self.project.shop.ping, None, metadata)


class WordsProject(OTelShopProject):
    words = Slot(WordsUnit)


class ProbingChecker(PermissionsChecker):
    """Slow, logs, and runs an operation of its own: none of it is measured."""

    project: "ShopProject"

    def __init__(self) -> None:
        super().__init__()
        self.contexts: list[dict[str, object]] = []

    @t.override
    async def _is_allowed(
        self,
        operation_cls: type[BaseOperation[t.Any, t.Any]],
        required: Permissions,
        metadata: OperationMetadata,
    ) -> bool:
        self.contexts.append(dict(get_log_context()))
        logging.getLogger(__name__).info("checking")
        await asyncio.sleep(CHECK_TIME)
        operations = self.project.operations
        root = operations.create_metadata(caller=ROOT)
        await operations.run(self.project.shop.ping, None, root)
        return await super()._is_allowed(operation_cls, required, metadata)


class ProbingOperationsUnit(OTelOperationsUnit):
    checker = Slot(ProbingChecker)


class ProbingProject(OTelShopProject):
    operations = Slot(ProbingOperationsUnit)


CHECK_TIME: t.Final = 0.3

ROOT: t.Final = Caller(uid="root", is_root=True)
PAYER: t.Final = Caller(
    uid="payer", permissions=Permissions({"shop": ShopUnit.Flags.PAY})
)
CASHIER: t.Final = Caller(
    uid="cashier",
    permissions=Permissions(
        {"shop": ShopUnit.Flags.PAY, "shop.stock": StockUnit.Flags.READ}
    ),
)
NOBODY: t.Final = Caller(uid="nobody")
STAFF: t.Final = Caller(
    uid="staff",
    permissions=Permissions({"shop": ShopUnit.Flags.PAY | ShopUnit.Flags.AUDIT}),
)


def get_spans(project: Observed) -> tuple[ReadableSpan, ...]:
    """The spans the unit of ``project`` was told, the first ended first."""
    return project.otel.exporter.get_finished_spans()


def get_points(project: Observed) -> list[HistogramDataPoint]:
    """The points of the histogram of the durations of ``project``."""
    data = project.otel.reader.get_metrics_data()
    points: list[HistogramDataPoint] = []
    for resource_metrics in data.resource_metrics if data else ():
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                if metric.name == DURATION:
                    points.extend(t.cast(t.Any, metric.data).data_points)
    return points


class LogRecorder(logging.Handler):
    """
    Keeps the records of the whole process with their log context, as the
    handler of the project does with its filter, and removes itself.
    """

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.addFilter(LogContextFilter())
        self.records: list[logging.LogRecord] = []

    def __enter__(self) -> t.Self:
        root = logging.getLogger()
        self._level = root.level
        root.setLevel(logging.DEBUG)
        root.addHandler(self)
        return self

    def __exit__(self, *exc: object) -> None:
        root = logging.getLogger()
        root.removeHandler(self)
        root.setLevel(self._level)

    @t.override
    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)

    def get_contexts(self, logger: str) -> list[dict[str, object]]:
        """The log context of each record of ``logger`` and its children."""
        return [
            dict(getattr(record, "cvars"))
            for record in self.records
            if record.name == logger or record.name.startswith(f"{logger}.")
        ]


def iter_attrs(span: ReadableSpan) -> Iterable[object]:
    """Every value of the attributes of ``span``, its status description too."""
    yield from (span.attributes or {}).values()
    yield span.status.description


def get_metadata(
    project: ShopProject, caller: Caller = ROOT, run_uid: str = "run-1"
) -> OperationMetadata:
    """The metadata of a run of ``caller``, its uid given so a test can tell it."""
    return project.operations.create_metadata(caller=caller, run_uid=run_uid)


def get_attr(span: ReadableSpan, key: str) -> object:
    """The attribute ``key`` of ``span``; a test of a missing one fails by it."""
    return (span.attributes or {})[key]


def get_elapsed(span: ReadableSpan) -> float:
    """The seconds ``span`` took."""
    if span.start_time is None or span.end_time is None:
        raise AssertionError(f"{span.name}: the span has not ended")
    return (span.end_time - span.start_time) / 1e9


def get_parent_id(span: ReadableSpan) -> int | None:
    """The id of the span ``span`` is the child of, none for a root."""
    return span.parent.span_id if span.parent else None


def get_attrs(point: HistogramDataPoint) -> dict[str, object]:
    """The attributes of ``point``."""
    return dict(point.attributes or {})


def get_span(project: Observed) -> ReadableSpan:
    """The one span ``project`` was told."""
    spans = get_spans(project)
    if len(spans) != 1:
        raise AssertionError(f"one span expected, {len(spans)} told")
    return spans[0]


def get_point(project: Observed) -> HistogramDataPoint:
    """The one point of the durations ``project`` was told."""
    points = get_points(project)
    if len(points) != 1:
        raise AssertionError(f"one point expected, {len(points)} told")
    return points[0]
