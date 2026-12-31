"""
The units of a shop that declare metrics, the projects they run in, and what a
test reads of the metrics told.

The names of the metrics are written here as the contract they are, never
read from the code under test.
"""

import enum
import os
import typing as t
import unittest
import weakref
from collections.abc import Mapping
from unittest import mock

from ingots.defaults import Project
from ingots.defaults.operations import (
    BaseOperation,
    OperationMetadata,
    OperationsOwner,
    Permissions,
)
from ingots.defaults.settings.configs import ListConfig
from ingots.puer import Factories, Factory, Slot, Unit
from opentelemetry.sdk.metrics.export import Metric

from ingot_otel import (
    OTelBounded,
    OTelBucketsConfig,
    OTelCounterSlot,
    OTelHistogramSlot,
    OTelProject,
)
from ingot_otel.settings import OTelConfigs, OTelSettingsUnit

from .operations.operations_fixtures import Observed
from .otel.otel_fixtures import ObservedOTelUnit

PAID = "shop.payments"
OPENED = "shop.opened"
AMOUNT = "shop.payment.amount"
SIZE = "shop.size"
CALLS = "shop.calls"
PLAIN = "shop.plain"


class PayMethod(enum.StrEnum):
    CARD = "card"
    CASH = "cash"


class PaidOTelAttrs(t.TypedDict):
    method: PayMethod
    is_first: bool


class AmountOTelAttrs(t.TypedDict):
    currency: t.Literal["eur", "usd"]


# The keys of the conventions of OpenTelemetry: no class can spell them.
CallsOTelAttrs = t.TypedDict(
    "CallsOTelAttrs",
    {
        "http.route": OTelBounded[str],
        "http.response.status_code": t.NotRequired[OTelBounded[int]],
        "error.type": t.NotRequired[OTelBounded[str]],
    },
)


CARD: PaidOTelAttrs = {"method": PayMethod.CARD, "is_first": True}
EUR: AmountOTelAttrs = {"currency": "eur"}


class ShopConfigs(OTelConfigs):
    SHOP_PAYMENT_AMOUNT_BUCKETS = OTelBucketsConfig((1, 10, 100))


class AppConfigs(ShopConfigs):
    """Declares the config of the shop again, as an application may."""

    SHOP_PAYMENT_AMOUNT_BUCKETS = OTelBucketsConfig(
        (*ShopConfigs.SHOP_PAYMENT_AMOUNT_BUCKETS.default, 1000)
    )


class OtherKindConfigs(ShopConfigs):
    """Has a config of the name, but no config of the buckets."""

    SHOP_PAYMENT_AMOUNT_BUCKETS = ListConfig(float, (1.0, 10.0))


class ShopSettingsUnit(OTelSettingsUnit):
    configs = Slot(ShopConfigs)


class AppSettingsUnit(ShopSettingsUnit):
    configs = Slot(AppConfigs)


class OtherKindSettingsUnit(ShopSettingsUnit):
    configs = Slot(OtherKindConfigs)


class PayOperation(BaseOperation[int, None]):
    """Pays, and publishes the event: it counts nothing itself."""

    project: "MetricsProject"
    parent: "PaymentsUnit"

    @t.override
    def _get_permissions(self) -> Permissions:
        return Permissions()

    @t.override
    async def _run(self, parameters: int, metadata: OperationMetadata) -> None:
        self.project.events.publish(self.parent.ev_paid, parameters, metadata)


class CountPaidOperation(BaseOperation[int, None]):
    """The subscriber of the event: it tells the metrics."""

    parent: "PaymentsUnit"

    @t.override
    def _get_permissions(self) -> Permissions:
        return Permissions()

    @t.override
    async def _run(self, parameters: int, metadata: OperationMetadata) -> None:
        self.parent.mt_paid.add(1, CARD)
        self.parent.mt_amount.record(parameters, EUR)


class PaymentsUnit(OperationsOwner, Unit):
    op_pay = Factory(PayOperation)
    ev_paid = Factories[BaseOperation[int, None]](CountPaidOperation)

    mt_calls = OTelCounterSlot(CALLS, CallsOTelAttrs)
    mt_paid = OTelCounterSlot(
        PAID, PaidOTelAttrs, unit="{payment}", description="Payments made."
    )
    mt_opened = OTelCounterSlot(OPENED)
    mt_amount = OTelHistogramSlot(
        AMOUNT, AmountOTelAttrs, buckets=(1, 10, 100), unit="EUR", description="Paid."
    )
    mt_plain = OTelHistogramSlot(PLAIN, buckets=(1, 10))


class SizedUnit(Unit):
    """Its buckets are those of a config, read from the configs of the project."""

    mt_size = OTelHistogramSlot(SIZE, buckets=ShopConfigs.SHOP_PAYMENT_AMOUNT_BUCKETS)


class RenamedUnit(PaymentsUnit):
    """Declares a slot again, under another name of the metric."""

    mt_opened = OTelCounterSlot("shop.renamed")


class MetricsProject(OTelProject):
    otel = Slot(ObservedOTelUnit)
    payments = Slot(PaymentsUnit)


class TwinsProject(OTelProject):
    """The class of one unit in two slots."""

    otel = Slot(ObservedOTelUnit)
    first = Slot(PaymentsUnit)
    second = Slot(PaymentsUnit)


class SizedProject(OTelProject):
    settings = Slot(ShopSettingsUnit)
    otel = Slot(ObservedOTelUnit)
    sized = Slot(SizedUnit)


class AppSizedProject(SizedProject):
    """Declares the config again, its prefix the one of a deployment."""

    env_configs_prefix = "APP"
    settings = Slot(AppSettingsUnit)


class RenamedProject(OTelProject):
    otel = Slot(ObservedOTelUnit)
    payments = Slot(RenamedUnit)


class OtherKindProject(SizedProject):
    settings = Slot(OtherKindSettingsUnit)


class LackingProject(OTelProject):
    """Its configs have no config of the buckets of the unit."""

    otel = Slot(ObservedOTelUnit)
    sized = Slot(SizedUnit)


class JoinedProject(Project):
    """Joins the units of the addon, not its project."""

    settings = Slot(OTelSettingsUnit)
    otel = Slot(ObservedOTelUnit)
    payments = Slot(PaymentsUnit)

    @t.override
    async def _configure(self) -> None:
        await super()._configure()
        await self.otel


class PlainProject(Project):
    """Does not join OTelProject."""

    payments = Slot(PaymentsUnit)


def find_metric(project: Observed, name: str) -> Metric | None:
    """The metric ``name`` the reader of ``project`` has, none if it has not."""
    data = project.otel.reader.get_metrics_data()
    for resource_metrics in data.resource_metrics if data else ():
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                if metric.name == name:
                    return metric
    return None


def get_metric(project: Observed, name: str) -> Metric:
    """The metric ``name``; a test of a missing one fails by it."""
    metric = find_metric(project, name)
    if metric is None:
        raise AssertionError(f"{name}: the reader has no such metric")
    return metric


def get_points(project: Observed, name: str) -> list[t.Any]:
    """The points of the metric ``name``, none if the reader has no such."""
    metric = find_metric(project, name)
    return list(t.cast(t.Any, metric.data).data_points) if metric else []


def get_point(project: Observed, name: str) -> t.Any:
    """The one point of the metric ``name``."""
    points = get_points(project, name)
    if len(points) != 1:
        raise AssertionError(f"{name}: one point expected, {len(points)} told")
    return points[0]


async def configure(
    case: unittest.IsolatedAsyncioTestCase,
    project: Project,
    environ: Mapping[str, str] = {},
) -> None:
    """
    Configures ``project`` by the environment of its prefix, ``environ`` added,
    its logging left to the run; it is shut down after the test, if it lives.
    """
    prefix = f"{project.env_configs_prefix}_"
    values = {"IS_CONFIGURE_LOGGING": "off", "IS_PRINT_CONFIGS": "off", **environ}
    ref = weakref.ref(project)

    async def shut_down() -> None:
        if (alive := ref()) is not None:
            await alive._do_shut_down()

    case.addAsyncCleanup(shut_down)
    with mock.patch.dict(os.environ, {prefix + name: v for name, v in values.items()}):
        await project._configure()
