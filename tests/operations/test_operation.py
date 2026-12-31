"""The attributes an operation tells of its own: ``OTelOperation``."""

import asyncio
import enum
import logging
import types
import typing as t
from collections.abc import Mapping

from ingots.defaults import Project
from ingots.defaults.operations import (
    OperationMetadata,
    OperationPermissionsError,
    Permissions,
)
from ingots.puer import Factory, Slot
from ingots.testing import ProjectFixture, ProjectTestCase

import ingot_otel
from ingot_otel.operations import OTelOperation

from .operations_fixtures import (
    CLASS,
    ERROR,
    NAME,
    NOBODY,
    OUTCOME,
    PAYER,
    RUN_UID,
    SECRET,
    InsufficientFunds,
    OTelShopProject,
    PayOperation,
    PayParameters,
    ShopProject,
    ShopUnit,
    SleepOperation,
    get_attrs,
    get_metadata,
    get_point,
    get_span,
)


class Method(enum.StrEnum):
    CARD = "card"
    CASH = "cash"


class TaggedOTelAttrs(t.TypedDict):
    method: t.Required[Method]
    large: bool
    tier: t.NotRequired[t.Literal["gold"] | bool]


class StrOTelAttrs(t.TypedDict):
    method: str


class IntOTelAttrs(t.TypedDict):
    count: int


class UnionOTelAttrs(t.TypedDict):
    large: bool
    tier: t.NotRequired[bool | str]


class WideOTelAttrs(TaggedOTelAttrs):
    email: str


type Tier = t.Literal["gold", "silver"]


class Color(enum.Enum):
    RED = "red"


class Name(str):
    """A string of any value."""


ErrorTypeOTelAttrs = t.TypedDict("ErrorTypeOTelAttrs", {"error.type": bool})
OutcomeOTelAttrs = t.TypedDict("OutcomeOTelAttrs", {"ingots.operation.outcome": bool})


def create_operation(attrs_cls: t.Any) -> None:
    types.new_class("NewOperation", (OTelOperation[PayParameters, int, attrs_cls],))


def tag(parameters: PayParameters) -> TaggedOTelAttrs:
    attrs: TaggedOTelAttrs = {
        "method": Method.CARD if parameters.amount % 2 else Method.CASH,
        "large": parameters.amount > 100,
    }
    if parameters.amount >= 50:
        attrs["tier"] = "gold"
    return attrs


class TaggedPayOperation(
    OTelOperation[PayParameters, int, TaggedOTelAttrs], PayOperation
):
    calls: t.ClassVar[list[PayParameters]] = []

    @t.override
    def _get_otel_attrs(self, parameters: PayParameters) -> TaggedOTelAttrs:
        self.calls.append(parameters)
        return tag(parameters)


class RenamedPayOperation(TaggedPayOperation):
    """What a contrib is: it sets the class of the operation of the core."""

    OTEL_CLASS = "PayOperation"


class AppPayOperation(RenamedPayOperation):
    """What an application makes of the operation of a contrib."""


class FaultyPayOperation(TaggedPayOperation):
    error: t.ClassVar[BaseException] = RuntimeError(SECRET)

    @t.override
    def _get_otel_attrs(self, parameters: PayParameters) -> TaggedOTelAttrs:
        raise self.error


class NonePayOperation(TaggedPayOperation):
    """Its hook forgets to return."""

    @t.override
    def _get_otel_attrs(self, parameters: PayParameters) -> TaggedOTelAttrs:
        return t.cast(TaggedOTelAttrs, None)


class CancellingPayOperation(FaultyPayOperation):
    error = asyncio.CancelledError()


class LoosePayOperation(TaggedPayOperation):
    """Gives a value its type does not allow."""

    @t.override
    def _get_otel_attrs(self, parameters: PayParameters) -> TaggedOTelAttrs:
        return t.cast(
            TaggedOTelAttrs, {"method": "crypto", "large": parameters.amount > 100}
        )


class SleepingOperation(OTelOperation[float, None, TaggedOTelAttrs], SleepOperation):
    @t.override
    def _get_otel_attrs(self, parameters: float) -> TaggedOTelAttrs:
        return {"method": Method.CARD, "large": False}


class QuoteOperation(OTelOperation[PayParameters, str, TaggedOTelAttrs]):
    """A new operation, no other extended."""

    @t.override
    def _get_permissions(self) -> Permissions:
        return Permissions()

    @t.override
    async def _run(self, parameters: PayParameters, metadata: OperationMetadata) -> str:
        return f"{parameters.amount} EUR"

    @t.override
    def _get_otel_attrs(self, parameters: PayParameters) -> TaggedOTelAttrs:
        return tag(parameters)


class TaggedShopUnit(ShopUnit):
    quote = Factory(QuoteOperation)
    tagged = Factory(TaggedPayOperation)
    renamed = Factory(RenamedPayOperation)
    app = Factory(AppPayOperation)
    faulty = Factory(FaultyPayOperation)
    none = Factory(NonePayOperation)
    cancelling = Factory(CancellingPayOperation)
    loose = Factory(LoosePayOperation)
    sleeping = Factory(SleepingOperation)


class TaggedProject(OTelShopProject):
    shop = Slot(TaggedShopUnit)


class PlainTaggedProject(ShopProject):
    """Nothing of OpenTelemetry in it, but an operation that has attributes."""

    shop = Slot(TaggedShopUnit)


OK_SPAN = {NAME: "shop.tagged", CLASS: "TaggedPayOperation", OUTCOME: "ok"}
ATTRS_OF_70 = {"method": "cash", "large": False, "tier": "gold"}


class TaggedTestCase(ProjectTestCase):
    project = ProjectFixture(TaggedProject)

    @t.override
    def setUp(self) -> None:
        TaggedPayOperation.calls.clear()

    async def test_the_span_and_the_point_have_them_beside_those_of_the_addon(
        self,
    ) -> None:
        shop = self.project.shop
        result = await self.project.operations.run(
            shop.tagged, PayParameters(70), get_metadata(self.project, PAYER)
        )

        self.assertEqual(result, 70)
        self.assertEqual(
            dict(get_span(self.project).attributes or {}),
            OK_SPAN | ATTRS_OF_70 | {RUN_UID: "run-1"},
        )
        self.assertEqual(get_attrs(get_point(self.project)), OK_SPAN | ATTRS_OF_70)

    async def test_it_is_an_operation_with_no_other_beside(self) -> None:
        result = await self.project.operations.run(
            self.project.shop.quote,
            PayParameters(70),
            get_metadata(self.project, PAYER),
        )

        self.assertEqual(result, "70 EUR")
        self.assertEqual(
            get_attrs(get_point(self.project)),
            {NAME: "shop.quote", CLASS: "QuoteOperation", OUTCOME: "ok"} | ATTRS_OF_70,
        )

    async def test_a_key_not_required_may_be_left_out(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(
            shop.tagged, PayParameters(5), get_metadata(self.project, PAYER)
        )

        told = OK_SPAN | {"method": "card", "large": False}
        self.assertEqual(get_attrs(get_point(self.project)), told)
        self.assertEqual(
            dict(get_span(self.project).attributes or {}), told | {RUN_UID: "run-1"}
        )

    async def test_a_failed_run_has_them(self) -> None:
        shop = self.project.shop
        with self.assertRaises(InsufficientFunds):
            await self.project.operations.run(
                shop.tagged, PayParameters(500), get_metadata(self.project, PAYER)
            )

        told = (
            OK_SPAN
            | {"method": "cash", "large": True, "tier": "gold"}
            | {OUTCOME: "failed", ERROR: "ShopErrors.InsufficientFunds"}
        )
        self.assertEqual(get_attrs(get_point(self.project)), told)
        self.assertEqual(
            dict(get_span(self.project).attributes or {}), told | {RUN_UID: "run-1"}
        )

    async def test_a_cancelled_run_has_them(self) -> None:
        shop = self.project.shop
        task = asyncio.create_task(
            self.project.operations.run(
                shop.sleeping, 30.0, get_metadata(self.project, PAYER)
            )
        )
        await asyncio.sleep(0.05)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

        told = {
            NAME: "shop.sleeping",
            CLASS: "SleepingOperation",
            OUTCOME: "cancelled",
            "method": "card",
            "large": False,
        }
        self.assertEqual(get_attrs(get_point(self.project)), told)
        self.assertEqual(
            dict(get_span(self.project).attributes or {}), told | {RUN_UID: "run-1"}
        )

    async def test_a_refused_run_has_none_and_its_parameters_are_not_looked_at(
        self,
    ) -> None:
        shop = self.project.shop
        with self.assertRaises(OperationPermissionsError):
            await self.project.operations.run(
                shop.tagged, PayParameters(70), get_metadata(self.project, NOBODY)
            )

        told = {
            NAME: "shop.tagged",
            CLASS: "TaggedPayOperation",
            OUTCOME: "refused",
            ERROR: "OperationPermissionsError",
        }
        self.assertEqual(get_attrs(get_point(self.project)), told)
        self.assertEqual(
            dict(get_span(self.project).attributes or {}), told | {RUN_UID: "run-1"}
        )
        self.assertEqual(TaggedPayOperation.calls, [])

    async def test_the_class_is_that_a_contrib_sets(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(
            shop.renamed, PayParameters(70), get_metadata(self.project, PAYER)
        )

        told = {NAME: "shop.renamed", CLASS: "PayOperation", OUTCOME: "ok"}
        self.assertEqual(get_attrs(get_point(self.project)), told | ATTRS_OF_70)
        self.assertEqual(
            dict(get_span(self.project).attributes or {}),
            told | ATTRS_OF_70 | {RUN_UID: "run-1"},
        )

    async def test_the_class_set_is_not_that_of_an_operation_extending_it(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(
            shop.app, PayParameters(70), get_metadata(self.project, PAYER)
        )

        self.assertEqual(get_attrs(get_point(self.project))[CLASS], "AppPayOperation")

    async def test_the_class_set_is_told_of_a_refused_run_too(self) -> None:
        shop = self.project.shop
        with self.assertRaises(OperationPermissionsError):
            await self.project.operations.run(
                shop.renamed, PayParameters(70), get_metadata(self.project, NOBODY)
            )

        self.assertEqual(get_attrs(get_point(self.project))[CLASS], "PayOperation")

    async def test_a_value_out_of_its_type_is_told_as_it_is_not_checked(self) -> None:
        shop = self.project.shop
        result = await self.project.operations.run(
            shop.loose, PayParameters(5), get_metadata(self.project, PAYER)
        )

        self.assertEqual(result, 5)
        told = get_attrs(get_point(self.project))
        self.assertEqual((told["method"], told["large"]), ("crypto", False))

    async def test_the_hook_failing_is_a_warning_and_the_operation_runs(self) -> None:
        shop = self.project.shop
        with self.assertLogs("ingot_otel", logging.WARNING) as logs:
            result = await self.project.operations.run(
                shop.faulty, PayParameters(70), get_metadata(self.project, PAYER)
            )

        self.assertEqual(result, 70)
        [record] = logs.records
        self.assertEqual(record.levelno, logging.WARNING)
        message = record.getMessage()
        self.assertIn("FaultyPayOperation", message)
        self.assertIn("RuntimeError", message)
        self.assertNotIn(SECRET, message)
        self.assertIsNone(record.exc_info)
        self.assertNotIn(SECRET, str(record.args))
        told = {NAME: "shop.faulty", CLASS: "FaultyPayOperation", OUTCOME: "ok"}
        self.assertEqual(get_attrs(get_point(self.project)), told)
        self.assertEqual(
            dict(get_span(self.project).attributes or {}), told | {RUN_UID: "run-1"}
        )

    async def test_the_hook_giving_nothing_is_a_warning_too(self) -> None:
        with self.assertLogs("ingot_otel", logging.WARNING):
            result = await self.project.operations.run(
                self.project.shop.none,
                PayParameters(70),
                get_metadata(self.project, PAYER),
            )

        self.assertEqual(result, 70)

    async def test_the_cancellation_of_the_hook_is_not_swallowed(self) -> None:
        shop = self.project.shop
        with self.assertRaises(asyncio.CancelledError):
            await self.project.operations.run(
                shop.cancelling, PayParameters(70), get_metadata(self.project, PAYER)
            )


class PlainProjectTestCase(ProjectTestCase):
    project = ProjectFixture(PlainTaggedProject)

    async def test_without_the_addon_the_operation_runs_as_that_of_the_core(
        self,
    ) -> None:
        TaggedPayOperation.calls.clear()
        shop = self.project.shop
        metadata: OperationMetadata = self.project.operations.create_metadata(
            caller=PAYER
        )
        result = await self.project.operations.run(
            shop.tagged, PayParameters(70), metadata
        )

        self.assertEqual(result, 70)
        self.assertEqual(TaggedPayOperation.calls, [])


class ClassCreationTestCase(ProjectTestCase):
    project = ProjectFixture(Project)

    def test_a_value_of_another_type_than_a_literal_enum_or_bool_is_refused(
        self,
    ) -> None:
        with self.subTest("str"), self.assertRaises(TypeError) as str_raised:

            class StrAttrsOperation(
                OTelOperation[PayParameters, int, StrOTelAttrs], PayOperation
            ):
                @t.override
                def _get_otel_attrs(self, parameters: PayParameters) -> StrOTelAttrs:
                    return {"method": "card"}

        with self.subTest("int"), self.assertRaises(TypeError) as int_raised:

            class IntAttrsOperation(
                OTelOperation[PayParameters, int, IntOTelAttrs], PayOperation
            ):
                @t.override
                def _get_otel_attrs(self, parameters: PayParameters) -> IntOTelAttrs:
                    return {"count": 1}

        with self.subTest("union with str"), self.assertRaises(TypeError) as raised:

            class UnionAttrsOperation(
                OTelOperation[PayParameters, int, UnionOTelAttrs], PayOperation
            ):
                @t.override
                def _get_otel_attrs(self, parameters: PayParameters) -> UnionOTelAttrs:
                    return {"large": False}

        self.assertIn("StrAttrsOperation", str(str_raised.exception))
        self.assertIn("method", str(str_raised.exception))
        self.assertIn("IntAttrsOperation", str(int_raised.exception))
        self.assertIn("count", str(int_raised.exception))
        self.assertIn("UnionAttrsOperation", str(raised.exception))
        self.assertIn("tier", str(raised.exception))

    def test_a_key_of_the_addon_is_refused(self) -> None:
        with self.subTest("error.type"), self.assertRaises(TypeError) as error_raised:

            class ErrorTypeOperation(
                OTelOperation[PayParameters, int, ErrorTypeOTelAttrs], PayOperation
            ):
                @t.override
                def _get_otel_attrs(
                    self, parameters: PayParameters
                ) -> ErrorTypeOTelAttrs:
                    return {"error.type": True}

        with self.subTest("ingots.*"), self.assertRaises(TypeError) as outcome_raised:

            class OutcomeKeyOperation(
                OTelOperation[PayParameters, int, OutcomeOTelAttrs], PayOperation
            ):
                @t.override
                def _get_otel_attrs(
                    self, parameters: PayParameters
                ) -> OutcomeOTelAttrs:
                    return {"ingots.operation.outcome": True}

        self.assertIn("ErrorTypeOperation", str(error_raised.exception))
        self.assertIn("error.type", str(error_raised.exception))
        self.assertIn("OutcomeKeyOperation", str(outcome_raised.exception))
        self.assertIn("ingots.operation.outcome", str(outcome_raised.exception))

    def test_attributes_of_no_typed_dict_are_refused(self) -> None:
        for attrs_cls in (Mapping[str, str], dict[str, bool], t.Any):
            with self.subTest(attrs_cls), self.assertRaises(TypeError) as raised:
                create_operation(attrs_cls)
            self.assertIn("NewOperation", str(raised.exception))

    def test_a_hook_giving_more_than_its_base_is_checked(self) -> None:
        with self.assertRaises(TypeError) as raised:

            class WidePayOperation(TaggedPayOperation):
                @t.override
                def _get_otel_attrs(self, parameters: PayParameters) -> WideOTelAttrs:
                    raise AssertionError

        self.assertIn("WidePayOperation", str(raised.exception))
        self.assertIn("email", str(raised.exception))

    def test_a_generic_base_leaves_the_check_to_its_subclass(self) -> None:
        class GenericOperation[AttrsType: Mapping[str, object]](
            OTelOperation[PayParameters, int, AttrsType], PayOperation
        ):
            """A base of several operations, their attributes not known yet."""

        with self.assertRaises(TypeError) as raised:

            class StrOperation(GenericOperation[StrOTelAttrs]):
                @t.override
                def _get_otel_attrs(self, parameters: PayParameters) -> StrOTelAttrs:
                    raise AssertionError

        self.assertIn("StrOperation", str(raised.exception))

    def test_the_kinds_of_values(self) -> None:
        for kind, is_taken in (
            (Tier, True),  # an alias of a literal
            (Method, True),
            (Color, False),  # told by its repr
            (Name, False),
        ):
            # made at run time: mypy takes no variable for a type
            attrs_cls = t.cast(t.Any, t.TypedDict)("Attrs", {"kind": kind})
            with self.subTest(kind):
                if is_taken:
                    create_operation(attrs_cls)
                    continue
                with self.assertRaises(TypeError):
                    create_operation(attrs_cls)

    def test_it_is_exported_by_the_package_and_the_root(self) -> None:
        self.assertIs(ingot_otel.OTelOperation, OTelOperation)
