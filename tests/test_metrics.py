"""The metrics of a unit: the slots of a counter and a histogram."""

import gc
import math
import typing as t
import unittest
import weakref

from ingots.defaults.settings.configs import ListConfig
from ingots.puer import Slot, Unit
from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_otel import OTelBounded, OTelCounterSlot, OTelHistogramSlot
from ingot_otel.metrics import OTelCounter, OTelHistogram

from .metrics_fixtures import (
    AMOUNT,
    CALLS,
    CARD,
    EUR,
    OPENED,
    PAID,
    PLAIN,
    SIZE,
    AmountOTelAttrs,
    AppSizedProject,
    JoinedProject,
    LackingProject,
    MetricsProject,
    OtherKindProject,
    PaidOTelAttrs,
    PaymentsUnit,
    PayMethod,
    PlainProject,
    RenamedProject,
    ShopConfigs,
    SizedProject,
    TwinsProject,
    configure,
    find_metric,
    get_metric,
    get_point,
    get_points,
)
from .operations.operations_fixtures import ROOT, get_attrs

type Route = OTelBounded[str]


class CounterTestCase(ProjectTestCase):
    project = ProjectFixture(MetricsProject)

    async def test_add_adds_to_the_point_of_the_counter(self) -> None:
        self.project.payments.mt_paid.add(2, CARD)

        point = get_point(self.project, PAID)
        self.assertEqual(point.value, 2)
        self.assertEqual(get_attrs(point), {"method": "card", "is_first": True})

    async def test_attributes_of_the_conventions_are_told_as_given(self) -> None:
        counter = self.project.payments.mt_calls
        counter.add(1, {"http.route": "/orders/{uid}"})
        failed = {"http.route": "/orders/{uid}", "error.type": "500"}
        counter.add(
            1,
            {
                "http.route": "/orders/{uid}",
                "http.response.status_code": 500,
                "error.type": "500",
            },
        )

        self.assertCountEqual(
            [get_attrs(point) for point in get_points(self.project, CALLS)],
            [
                {"http.route": "/orders/{uid}"},
                {**failed, "http.response.status_code": 500},
            ],
        )

    async def test_adds_of_one_set_of_attributes_add_up(self) -> None:
        counter = self.project.payments.mt_paid
        counter.add(2, CARD)
        counter.add(3, CARD)

        self.assertEqual(get_point(self.project, PAID).value, 5)

    async def test_each_set_of_attributes_has_a_point_of_its_own(self) -> None:
        counter = self.project.payments.mt_paid
        counter.add(1, CARD)
        counter.add(4, {"method": PayMethod.CASH, "is_first": True})
        counter.add(7, {"method": PayMethod.CARD, "is_first": False})

        values = {
            (point.attributes["method"], point.attributes["is_first"]): point.value
            for point in get_points(self.project, PAID)
        }
        self.assertEqual(
            values, {("card", True): 1, ("cash", True): 4, ("card", False): 7}
        )

    async def test_the_name_the_unit_and_the_description_are_those_given(self) -> None:
        self.project.payments.mt_paid.add(
            1, {"method": PayMethod.CASH, "is_first": False}
        )

        metric = get_metric(self.project, PAID)
        self.assertEqual(metric.unit, "{payment}")
        self.assertEqual(metric.description, "Payments made.")

    async def test_the_unit_is_1_and_the_description_empty_by_default(self) -> None:
        self.project.payments.mt_opened.add(1)

        metric = get_metric(self.project, OPENED)
        self.assertEqual(metric.unit, "1")
        self.assertEqual(metric.description, "")

    async def test_a_counter_without_attributes_adds_with_none(self) -> None:
        counter = self.project.payments.mt_opened
        counter.add(1)
        counter.add(2)

        point = get_point(self.project, OPENED)
        self.assertEqual(point.value, 3)
        self.assertEqual(get_attrs(point), {})

    async def test_a_negative_amount_is_refused_by_the_sdk_nothing_counted(
        self,
    ) -> None:
        counter = self.project.payments.mt_opened
        counter.add(2)

        with self.assertLogs("opentelemetry", "WARNING"):
            counter.add(-1)

        self.assertEqual(get_point(self.project, OPENED).value, 2)


class HistogramTestCase(ProjectTestCase):
    project = ProjectFixture(MetricsProject)

    async def test_record_gives_a_point_with_the_bounds_given(self) -> None:
        self.project.payments.mt_amount.record(42, EUR)

        point = get_point(self.project, AMOUNT)
        self.assertEqual(tuple(point.explicit_bounds), (1, 10, 100))
        self.assertEqual(tuple(point.bucket_counts), (0, 0, 1, 0))
        self.assertEqual(point.count, 1)
        self.assertEqual(point.sum, 42)
        self.assertEqual(get_attrs(point), EUR)

    async def test_each_value_falls_into_its_bucket(self) -> None:
        histogram = self.project.payments.mt_amount
        for value in (0.5, 5, 50, 500, 600):
            histogram.record(value, {"currency": "usd"})

        point = get_point(self.project, AMOUNT)
        self.assertEqual(tuple(point.bucket_counts), (1, 1, 1, 2))
        self.assertEqual(point.count, 5)

    async def test_the_unit_and_the_description_are_those_given(self) -> None:
        self.project.payments.mt_amount.record(1, EUR)

        metric = get_metric(self.project, AMOUNT)
        self.assertEqual(metric.unit, "EUR")
        self.assertEqual(metric.description, "Paid.")

    async def test_the_unit_is_1_and_the_description_empty_by_default(self) -> None:
        self.project.payments.mt_plain.record(5)

        metric = get_metric(self.project, PLAIN)
        self.assertEqual(metric.unit, "1")
        self.assertEqual(metric.description, "")
        point = get_point(self.project, PLAIN)
        self.assertEqual(tuple(point.explicit_bounds), (1, 10))
        self.assertEqual(get_attrs(point), {})

    async def test_the_buckets_are_required(self) -> None:
        slot = t.cast(t.Any, OTelHistogramSlot)

        with self.assertRaises(TypeError):
            slot("shop.size")


class SlotTestCase(ProjectTestCase):
    project = ProjectFixture(MetricsProject)

    async def test_on_the_class_the_slot_is_the_slot_itself(self) -> None:
        self.assertIsInstance(PaymentsUnit.mt_paid, OTelCounterSlot)
        self.assertIsInstance(PaymentsUnit.mt_amount, OTelHistogramSlot)

    async def test_on_a_unit_the_slot_gives_the_same_object_each_time(self) -> None:
        payments = self.project.payments

        self.assertIsInstance(payments.mt_paid, OTelCounter)
        self.assertIsInstance(payments.mt_amount, OTelHistogram)
        self.assertIs(payments.mt_paid, payments.mt_paid)
        self.assertIs(payments.mt_amount, payments.mt_amount)

    async def test_a_value_set_raises_attribute_error(self) -> None:
        payments = self.project.payments
        before = payments.mt_paid

        with self.assertRaises(AttributeError):
            setattr(payments, "mt_paid", object())

        self.assertIs(payments.mt_paid, before)

    async def test_a_metric_is_no_entity_and_no_slot_of_the_tree(self) -> None:
        payments = self.project.payments
        payments.mt_paid.add(1, CARD)
        payments.mt_amount.record(1, EUR)

        names = {name for name, _ in PaymentsUnit.slots_iter()}
        self.assertEqual(names, {"op_pay"})
        walked = {name for name, _ in MetricsProject.slots_walk()}
        self.assertFalse({name for name in walked if "mt_" in name})
        for entity in self.project.slots_walk_entities():
            self.assertNotIsInstance(entity, (OTelCounter, OTelHistogram))


class RedeclaredTestCase(ProjectTestCase):
    project = ProjectFixture(RenamedProject)

    async def test_a_slot_declared_again_tells_under_its_new_name(self) -> None:
        self.project.payments.mt_opened.add(3)

        self.assertEqual(get_point(self.project, "shop.renamed").value, 3)
        self.assertIsNone(find_metric(self.project, OPENED))


class NotConfiguredTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_before_the_project_is_configured_nothing_is_told(self) -> None:
        project = MetricsProject()
        payments = project.payments

        with self.assertNoLogs(level="WARNING"):
            payments.mt_paid.add(5, CARD)
            payments.mt_opened.add(1)
            payments.mt_amount.record(5, EUR)

    async def test_the_instrument_held_tells_once_the_project_is_configured(
        self,
    ) -> None:
        project = MetricsProject()
        payments = project.payments
        counter, histogram = payments.mt_opened, payments.mt_amount
        counter.add(5)
        histogram.record(500, EUR)

        await configure(self, project)
        counter.add(1)
        histogram.record(5, EUR)

        self.assertIs(counter, payments.mt_opened)
        self.assertIs(histogram, payments.mt_amount)
        self.assertEqual(get_point(project, OPENED).value, 1)
        point = get_point(project, AMOUNT)
        self.assertEqual(point.count, 1)
        self.assertEqual(point.sum, 5)


class ShutDownTestCase(ProjectTestCase):
    project = ProjectFixture(MetricsProject)

    async def test_after_the_shutdown_neither_add_nor_record_raises(self) -> None:
        payments = self.project.payments
        told = payments.mt_paid
        told.add(1, CARD)
        payments.mt_amount.record(1, EUR)

        await self.project._do_shut_down()

        told.add(1, CARD)
        payments.mt_amount.record(2, EUR)
        # never asked for before the shutdown
        payments.mt_opened.add(1)
        payments.mt_plain.record(1)


class OutlivedTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_an_instrument_held_longer_than_its_project_tells_nothing(
        self,
    ) -> None:
        project = MetricsProject()
        counter = project.payments.mt_opened
        histogram = project.payments.mt_amount
        await configure(self, project)
        counter.add(1)
        await project._do_shut_down()
        ref = weakref.ref(project)

        del project
        gc.collect()

        self.assertIsNone(ref(), "the instrument keeps its project alive")
        counter.add(1)
        histogram.record(1, EUR)

    async def test_the_same_of_a_project_never_configured(self) -> None:
        project = MetricsProject()
        counter = project.payments.mt_opened
        ref = weakref.ref(project)

        del project
        gc.collect()

        self.assertIsNone(ref())
        counter.add(1)


class NotJoinedTestCase(unittest.TestCase):
    def test_the_first_access_raises_naming_the_unit_the_slot_and_the_addon(
        self,
    ) -> None:
        project = PlainProject()  # held: its units refer to it weakly

        for name in ("mt_paid", "mt_amount"):
            with self.subTest(name):
                with self.assertRaises(TypeError) as raised:
                    getattr(project.payments, name)

                message = str(raised.exception)
                self.assertIn(name, message)
                self.assertIn("PaymentsUnit", message)
                self.assertIn("OTelProject", message)


class UnitsJoinedTestCase(ProjectTestCase):
    project = ProjectFixture(JoinedProject)

    async def test_the_units_of_the_addon_without_its_project_are_enough(self) -> None:
        self.project.payments.mt_opened.add(1)

        self.assertEqual(get_point(self.project, OPENED).value, 1)


class TwoPlacesTestCase(ProjectTestCase):
    project = ProjectFixture(TwinsProject)

    async def test_one_class_in_two_slots_tells_the_same_metric_added_up(self) -> None:
        self.project.first.mt_paid.add(2, CARD)
        self.project.second.mt_paid.add(3, CARD)
        self.project.first.mt_amount.record(5, EUR)
        self.project.second.mt_amount.record(50, EUR)

        self.assertEqual(get_point(self.project, PAID).value, 5)
        point = get_point(self.project, AMOUNT)
        self.assertEqual(point.count, 2)
        self.assertEqual(tuple(point.bucket_counts), (0, 1, 1, 0))


class TwoProjectsTestCase(ProjectTestCase):
    first = ProjectFixture(MetricsProject)
    second = ProjectFixture(MetricsProject)

    async def test_each_project_tells_its_own_readers_alone(self) -> None:
        self.first.payments.mt_opened.add(2)

        self.assertIsNone(find_metric(self.second, OPENED))

        self.second.payments.mt_opened.add(7)

        self.assertEqual(get_point(self.first, OPENED).value, 2)
        self.assertEqual(get_point(self.second, OPENED).value, 7)


class InheritanceTestCase(unittest.TestCase):
    def test_a_subclass_inherits_the_slots(self) -> None:
        class SubUnit(PaymentsUnit):
            pass

        self.assertIs(SubUnit.mt_paid, PaymentsUnit.mt_paid)
        self.assertIs(SubUnit.mt_amount, PaymentsUnit.mt_amount)

    def test_a_subclass_declares_one_again_of_the_same_kind(self) -> None:
        class SubUnit(PaymentsUnit):
            mt_paid = OTelCounterSlot("shop.paid.again", PaidOTelAttrs)
            mt_amount = OTelHistogramSlot(
                "shop.amount.again", AmountOTelAttrs, buckets=(5,)
            )

        self.assertIsNot(SubUnit.mt_paid, PaymentsUnit.mt_paid)
        self.assertIsInstance(SubUnit.mt_amount, OTelHistogramSlot)

    def test_a_counter_in_place_of_a_histogram_raises_at_the_class(self) -> None:
        with self.assertRaisesRegex(TypeError, "mt_amount.*does not extend"):

            class _(PaymentsUnit):
                mt_amount = OTelCounterSlot(AMOUNT)  # type: ignore[assignment]

    def test_a_histogram_in_place_of_a_counter_raises_at_the_class(self) -> None:
        with self.assertRaisesRegex(TypeError, "mt_opened.*does not extend"):

            class _(PaymentsUnit):
                mt_opened = OTelHistogramSlot(  # type: ignore[assignment]
                    OPENED, buckets=(1,)
                )

    def test_two_bases_declaring_different_metrics_under_one_attribute_raise(
        self,
    ) -> None:
        class Left(Unit):
            mt_x = OTelCounterSlot("shop.x", unit="{x}")

        variants: dict[str, t.Any] = {
            "name": OTelCounterSlot("shop.other", unit="{x}"),
            "unit": OTelCounterSlot("shop.x", unit="{y}"),
            "description": OTelCounterSlot("shop.x", unit="{x}", description="d"),
            "attrs": OTelCounterSlot("shop.x", AmountOTelAttrs, unit="{x}"),
            "kind": OTelHistogramSlot("shop.x", buckets=(1,), unit="{x}"),
        }
        for what, slot in variants.items():
            with self.subTest(what):
                body = {"mt_x": slot}
                right = type("Right", (Unit,), body)

                with self.assertRaises(TypeError):
                    type("Both", (Left, right), {})

    def test_the_conflict_of_two_bases_tells_the_metrics(self) -> None:
        class OtherUnit(Unit):
            mt_opened = OTelCounterSlot("shop.other")

        with self.assertRaisesRegex(TypeError, f"{OPENED}.*shop.other"):

            class BothUnit(PaymentsUnit, OtherUnit):
                pass

    def test_two_bases_declaring_different_buckets_raise(self) -> None:
        class Left(Unit):
            mt_x = OTelHistogramSlot("shop.x", buckets=(1, 10))

        class Right(Unit):
            mt_x = OTelHistogramSlot("shop.x", buckets=(1, 100))

        with self.assertRaises(TypeError):

            class _(Left, Right):
                pass

    def test_two_bases_declaring_histograms_of_other_names_raise(self) -> None:
        class Left(Unit):
            mt_x = OTelHistogramSlot("shop.x", buckets=(1, 10))

        class Right(Unit):
            mt_x = OTelHistogramSlot("shop.y", buckets=(1, 10))

        with self.assertRaises(TypeError):

            class _(Left, Right):
                pass

    def test_the_same_metric_of_two_bases_is_no_conflict(self) -> None:
        class Left(Unit):
            mt_x = OTelCounterSlot("shop.x", PaidOTelAttrs, unit="{x}", description="d")
            mt_h = OTelHistogramSlot("shop.h", AmountOTelAttrs, buckets=(1, 10))

        class Right(Unit):
            mt_x = OTelCounterSlot("shop.x", PaidOTelAttrs, unit="{x}", description="d")
            mt_h = OTelHistogramSlot("shop.h", AmountOTelAttrs, buckets=(1, 10))

        class Both(Left, Right):
            pass

        self.assertIsInstance(Both.mt_x, OTelCounterSlot)
        self.assertIsInstance(Both.mt_h, OTelHistogramSlot)

    def test_the_same_config_of_two_bases_is_no_conflict(self) -> None:
        class Left(Unit):
            mt_x = OTelHistogramSlot(
                "shop.x", buckets=ShopConfigs.SHOP_PAYMENT_AMOUNT_BUCKETS
            )

        class Right(Unit):
            mt_x = OTelHistogramSlot(
                "shop.x", buckets=ShopConfigs.SHOP_PAYMENT_AMOUNT_BUCKETS
            )

        class Both(Left, Right):
            pass

        self.assertIsInstance(Both.mt_x, OTelHistogramSlot)


class AttrsCheckTestCase(unittest.TestCase):
    def test_what_has_few_values_is_accepted(self) -> None:
        class Few(t.TypedDict):
            a: t.Literal["x", "y"]
            b: PayMethod
            c: bool
            d: t.Literal["x"] | PayMethod | bool

        class Unit1(Unit):
            mt_c = OTelCounterSlot("shop.c", Few)
            mt_h = OTelHistogramSlot("shop.h", Few, buckets=(1,))

        self.assertIsInstance(Unit1.mt_c, OTelCounterSlot)

    def test_a_type_of_many_values_raises_naming_the_metric_and_the_key(self) -> None:
        class Many(t.TypedDict):
            user_uid: str

        with self.assertRaises(TypeError) as raised:

            class _(Unit):
                mt_bad = OTelCounterSlot("shop.bad", Many)

        self.assertIn("shop.bad", str(raised.exception))
        self.assertIn("user_uid", str(raised.exception))

        with self.assertRaises(TypeError) as raised:

            class _Second(Unit):
                mt_bad = OTelHistogramSlot("shop.bad", Many, buckets=(1,))

        self.assertIn("shop.bad", str(raised.exception))
        self.assertIn("user_uid", str(raised.exception))

    def test_bounded_strings_and_numbers_are_accepted(self) -> None:
        class Bounded(t.TypedDict):
            route: OTelBounded[str]
            code: t.NotRequired[OTelBounded[int]]
            either: OTelBounded[str] | t.Literal[True]
            named: Route

        for slot in (
            OTelCounterSlot("shop.c", Bounded),
            OTelHistogramSlot("shop.h", Bounded, buckets=(1,)),
        ):
            self.assertIn("Bounded", repr(slot))

    def test_bounded_of_another_type_raises_naming_the_metric_and_the_key(self) -> None:
        wrong: dict[str, t.Any] = {
            "a float": OTelBounded[float],
            "a list": OTelBounded[list[str]],
            "of nothing": OTelBounded,
            "beside a str": OTelBounded[int] | str,
        }
        for name, kind in wrong.items():
            attrs = t.cast(t.Any, t.TypedDict)("attrs", {"bad_key": kind})
            with self.subTest(name), self.assertRaises(TypeError) as raised:
                OTelCounterSlot("shop.bad", attrs)
            self.assertIn("shop.bad", str(raised.exception))
            self.assertIn("bad_key", str(raised.exception))

    def test_the_refusal_of_a_str_names_the_way_out(self) -> None:
        attrs = t.cast(t.Any, t.TypedDict)("attrs", {"route": str})

        with self.assertRaisesRegex(TypeError, r"OTelBounded\[str\]"):
            OTelCounterSlot("shop.bad", attrs)

    def test_a_key_of_the_addon_raises_naming_the_metric_and_the_key(self) -> None:
        told = t.cast(t.Any, t.TypedDict)("told", {"ingots.operation.name": bool})

        with self.assertRaises(TypeError) as raised:
            OTelCounterSlot("shop.bad", told)

        self.assertIn("shop.bad", str(raised.exception))
        self.assertIn("ingots.operation.name", str(raised.exception))


class BucketsTestCase(unittest.TestCase):
    def test_bounds_of_numbers_in_ascending_order_are_accepted(self) -> None:
        for buckets in ((1,), (1, 2.5, 10), [0.1, 0.2], (-5, 0, 5)):
            with self.subTest(buckets=buckets):
                OTelHistogramSlot("shop.h", buckets=buckets)

    def test_bounds_of_another_type_raise_type_error_naming_the_metric(self) -> None:
        wrong: dict[str, t.Any] = {
            "a number": 5,
            "a str": "1,10",
            "a str item": ("1", 10),
            "a bool": (True, 5),
            "a bool last": (1, 5, False),
            "none item": (None, 5),
            "none": None,
            "a config of another kind": ListConfig(float, (1.0, 10.0)),
            "a set": {1, 10},
            "a generator": (n for n in (1, 10)),
        }
        for what, buckets in wrong.items():
            with self.subTest(what):
                with self.assertRaises(TypeError) as raised:
                    OTelHistogramSlot("shop.h", buckets=buckets)

                self.assertIn("shop.h", str(raised.exception))

    def test_bounds_that_are_none_unordered_or_not_finite_raise_value_error(
        self,
    ) -> None:
        wrong: dict[str, t.Any] = {
            "empty": (),
            "empty list": [],
            "descending": (10, 1),
            "equal": (1, 1),
            "one out of order": (1, 5, 3, 9),
            "nan": (1, math.nan),
            "inf": (1, math.inf),
            "minus inf": (-math.inf, 1),
            "too large for a float": (1, 10**400),
        }
        for what, buckets in wrong.items():
            with self.subTest(what):
                with self.assertRaises(ValueError) as raised:
                    OTelHistogramSlot("shop.h", buckets=buckets)

                self.assertIn("shop.h", str(raised.exception))


class ConfigBucketsTestCase(ProjectTestCase):
    project = ProjectFixture(SizedProject)

    async def test_the_bounds_are_those_of_the_config_of_the_project(self) -> None:
        self.project.sized.mt_size.record(50)

        point = get_point(self.project, SIZE)
        self.assertEqual(tuple(point.explicit_bounds), (1, 10, 100))


class ConfigOverriddenTestCase(ProjectTestCase):
    project = ProjectFixture(AppSizedProject)

    async def test_a_class_of_configs_declaring_it_again_wins(self) -> None:
        self.project.sized.mt_size.record(50)

        point = get_point(self.project, SIZE)
        self.assertEqual(tuple(point.explicit_bounds), (1, 10, 100, 1000))


class ConfigFromSourceTestCase(ProjectTestCase):
    project = ProjectFixture(
        SizedProject, configs={"SHOP_PAYMENT_AMOUNT_BUCKETS": "5, 50"}
    )

    async def test_a_value_of_a_source_wins_over_the_default(self) -> None:
        self.project.sized.mt_size.record(10)

        point = get_point(self.project, SIZE)
        self.assertEqual(tuple(point.explicit_bounds), (5, 50))


class ConfigFromEnvironmentTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_the_environment_wins_over_both_configs_for_one_held(self) -> None:
        project = AppSizedProject()
        histogram = project.sized.mt_size

        await configure(self, project, {"SHOP_PAYMENT_AMOUNT_BUCKETS": "10,100"})
        histogram.record(50)

        point = get_point(project, SIZE)
        self.assertEqual(tuple(point.explicit_bounds), (10, 100))


class ConfigLackingTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_every_access_raises_naming_the_metric_and_the_config(self) -> None:
        project = LackingProject()
        await configure(self, project)

        for _ in range(2):
            with self.assertRaises(TypeError) as raised:
                getattr(project.sized, "mt_size")

            message = str(raised.exception)
            self.assertIn(SIZE, message)
            self.assertIn("SHOP_PAYMENT_AMOUNT_BUCKETS", message)

    async def test_one_held_from_before_raises_at_its_first_record_once_configured(
        self,
    ) -> None:
        project = LackingProject()
        histogram = project.sized.mt_size
        histogram.record(1)

        await configure(self, project)

        with self.assertRaises(TypeError) as raised:
            histogram.record(1)

        message = str(raised.exception)
        self.assertIn(SIZE, message)
        self.assertIn("SHOP_PAYMENT_AMOUNT_BUCKETS", message)


class ConfigOfOtherKindTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_a_config_of_the_name_but_of_no_buckets_raises(self) -> None:
        project = OtherKindProject()
        await configure(self, project)

        for _ in range(2):
            with self.assertRaises(TypeError) as raised:
                getattr(project.sized, "mt_size")

            message = str(raised.exception)
            self.assertIn(SIZE, message)
            self.assertIn("SHOP_PAYMENT_AMOUNT_BUCKETS", message)

    async def test_one_held_from_before_raises_at_its_first_record(self) -> None:
        project = OtherKindProject()
        histogram = project.sized.mt_size
        histogram.record(1)

        await configure(self, project)

        with self.assertRaisesRegex(TypeError, "SHOP_PAYMENT_AMOUNT_BUCKETS"):
            histogram.record(1)


class SubscriberTestCase(ProjectTestCase):
    project = ProjectFixture(MetricsProject)

    async def test_a_metric_told_by_a_subscriber_is_counted_once_delivered(
        self,
    ) -> None:
        project = self.project
        operations = project.operations

        for amount in (42, 5):
            metadata = operations.create_metadata(caller=ROOT)
            await operations.run(project.payments.op_pay, amount, metadata)
        await project.events.join()

        point = get_point(project, PAID)
        self.assertEqual(point.value, 2)
        self.assertEqual(get_attrs(point), {"method": "card", "is_first": True})
        amounts = get_point(project, AMOUNT)
        self.assertEqual(amounts.count, 2)
        self.assertEqual(amounts.sum, 47)
        self.assertEqual(tuple(amounts.bucket_counts), (0, 1, 1, 0))


class TreeTestCase(unittest.TestCase):
    def test_a_unit_with_a_metric_lists_its_children_as_before(self) -> None:
        class WithSlot(Unit):
            child = Slot(PaymentsUnit)
            mt_x = OTelCounterSlot("shop.x")

        self.assertEqual([name for name, _ in WithSlot.slots_iter()], ["child"])
        self.assertIn("child.op_pay", dict(WithSlot.slots_walk()))


def _refused_by_mypy(unit: PaymentsUnit) -> None:
    """Never run: `make lint` tells an ignore that is not needed."""
    unit.mt_paid.add(1, CARD)
    unit.mt_opened.add(1)
    unit.mt_amount.record(1, EUR)
    unit.mt_plain.record(1)
    unit.mt_calls.add(1, {"http.route": "/orders"})
    unit.mt_paid.add(1)  # type: ignore[call-arg]
    unit.mt_calls.add(1, {"http.route": 1})  # type: ignore[typeddict-item]
    unit.mt_amount.record(1)  # type: ignore[call-arg]
    unit.mt_opened.add(1, {"x": 1})  # type: ignore[call-overload]
    unit.mt_plain.record(1, {"x": 1})  # type: ignore[call-overload]
    unit.mt_paid.add(1, {"method": PayMethod.CARD})  # type: ignore[typeddict-item]
    unit.mt_paid.add(
        1,
        {  # type: ignore[typeddict-unknown-key]
            "method": PayMethod.CARD,
            "is_first": True,
            "x": 1,
        },
    )
    unit.mt_paid.add(
        1,
        {"method": "card", "is_first": True},  # type: ignore[typeddict-item]
    )
    unit.mt_amount.record(
        1,
        {"currency": "gbp"},  # type: ignore[typeddict-item]
    )
