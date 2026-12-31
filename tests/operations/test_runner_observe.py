"""Each run of an operation: its span, its point, its attributes, its outcome."""

import asyncio
import gc
import weakref

from ingots.defaults.operations import OperationPermissionsError
from ingots.testing import ProjectFixture, ProjectTestCase
from opentelemetry.sdk.metrics.export import MetricsData
from opentelemetry.trace import StatusCode

from .operations_fixtures import (
    CASHIER,
    CHECK_TIME,
    CLASS,
    DURATION,
    ERROR,
    NAME,
    NOBODY,
    OUTCOME,
    PAYER,
    RUN_UID,
    SECRET,
    STAFF,
    InsufficientFunds,
    OTelShopProject,
    Paid,
    PayParameters,
    ProbingProject,
    get_attr,
    get_attrs,
    get_elapsed,
    get_metadata,
    get_point,
    get_points,
    get_span,
    get_spans,
    iter_attrs,
)


class RunsTestCase(ProjectTestCase):
    project = ProjectFixture(OTelShopProject)

    async def test_run_safe_gives_them_for_a_failure_it_swallows(self) -> None:
        shop = self.project.shop
        result = await self.project.operations.run_safe(
            shop.broken, None, get_metadata(self.project)
        )

        self.assertIsNone(result)
        span = get_span(self.project)
        self.assertEqual(get_attr(span, OUTCOME), "failed")
        point = get_point(self.project)
        self.assertEqual(point.count, 1)

    async def test_run_all_in_group_gives_them_for_each_operation(self) -> None:
        shop = self.project.shop
        await self.project.operations.run_all_in_group(
            shop.checks, PayParameters(5), get_metadata(self.project, CASHIER)
        )

        spans = get_spans(self.project)
        self.assertEqual(
            sorted(get_attr(span, CLASS) for span in spans),
            ["LimitOperation", "PayOperation"],
        )
        points = get_points(self.project)
        self.assertEqual([point.count for point in points], [1, 1])

    async def test_run_each_in_group_gives_them_for_each_subscriber(self) -> None:
        shop = self.project.shop
        await self.project.operations.run_each_in_group(
            shop.ev_paid, Paid(5), get_metadata(self.project, STAFF)
        )

        spans = get_spans(self.project)
        self.assertEqual(
            sorted(get_attr(span, CLASS) for span in spans),
            ["AuditOperation", "ReceiptOperation"],
        )
        self.assertEqual([point.count for point in get_points(self.project)], [1, 1])

    async def test_the_duration_is_a_histogram_in_seconds(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(shop.sleep, 0.1, get_metadata(self.project))

        data = self.project.otel.reader.get_metrics_data()
        self.assertIsInstance(data, MetricsData)
        if data is None:
            raise AssertionError("no metrics were collected")
        [metric] = [
            metric
            for scope in data.resource_metrics[0].scope_metrics
            for metric in scope.metrics
            if metric.name == DURATION
        ]
        self.assertEqual(metric.unit, "s")
        self.assertEqual(type(metric.data).__name__, "Histogram")
        point = get_point(self.project)
        self.assertGreaterEqual(point.sum, 0.09)
        self.assertLess(point.sum, 5)

    async def test_the_buckets_are_from_1_ms_to_10_seconds(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(shop.ping, None, get_metadata(self.project))

        bounds = get_point(self.project).explicit_bounds
        self.assertEqual((bounds[0], bounds[-1], len(bounds)), (0.001, 10, 13))


class AttributesTestCase(ProjectTestCase):
    project = ProjectFixture(OTelShopProject)

    async def test_the_span_has_the_attributes_of_the_run(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(
            shop.nested, None, get_metadata(self.project, run_uid="run-42")
        )

        span = get_span(self.project)
        self.assertEqual(
            dict(span.attributes or {}),
            {
                NAME: "shop.nested",
                CLASS: "Namespace.NestedOperation",
                OUTCOME: "ok",
                RUN_UID: "run-42",
            },
        )

    async def test_the_point_has_the_attributes_of_the_operation_alone(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(
            shop.nested, None, get_metadata(self.project, run_uid="run-42")
        )

        point = get_point(self.project)
        self.assertEqual(
            get_attrs(point),
            {
                NAME: "shop.nested",
                CLASS: "Namespace.NestedOperation",
                OUTCOME: "ok",
            },
        )


class OutcomesTestCase(ProjectTestCase):
    project = ProjectFixture(OTelShopProject)

    async def test_an_error_of_the_operation_is_failed(self) -> None:
        shop = self.project.shop
        with self.assertRaises(InsufficientFunds):
            await self.project.operations.run(
                shop.pay, PayParameters(500), get_metadata(self.project)
            )

        span = get_span(self.project)
        point = get_point(self.project)
        told = {
            NAME: "shop.pay",
            CLASS: "PayOperation",
            OUTCOME: "failed",
            ERROR: "ShopErrors.InsufficientFunds",
        }
        self.assertEqual(get_attrs(point), told)
        self.assertEqual(dict(span.attributes or {}), told | {RUN_UID: "run-1"})

    async def test_a_failure_takes_the_time_the_operation_took(self) -> None:
        shop = self.project.shop
        with self.assertRaises(ConnectionError):
            await self.project.operations.run(
                shop.fail_after, 0.05, get_metadata(self.project)
            )

        self.assertGreaterEqual(get_point(self.project).sum, 0.04)
        self.assertGreaterEqual(get_elapsed(get_span(self.project)), 0.04)

    async def test_a_cancellation_is_cancelled(self) -> None:
        shop = self.project.shop
        task = asyncio.create_task(
            self.project.operations.run(shop.sleep, 30.0, get_metadata(self.project))
        )
        await asyncio.sleep(0.05)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

        span = get_span(self.project)
        point = get_point(self.project)
        told = {NAME: "shop.sleep", CLASS: "SleepOperation", OUTCOME: "cancelled"}
        self.assertEqual(get_attrs(point), told)
        self.assertEqual(dict(span.attributes or {}), told | {RUN_UID: "run-1"})
        self.assertEqual(tuple(span.events), ())
        self.assertGreaterEqual(point.sum, 0.04)

    async def test_a_refusal_is_refused_with_its_span_and_its_point(self) -> None:
        shop = self.project.shop
        with self.assertRaises(OperationPermissionsError):
            await self.project.operations.run(
                shop.pay, PayParameters(5), get_metadata(self.project, NOBODY)
            )

        span = get_span(self.project)
        point = get_point(self.project)
        self.assertEqual(span.name, "shop.pay")
        told = {
            NAME: "shop.pay",
            CLASS: "PayOperation",
            OUTCOME: "refused",
            ERROR: "OperationPermissionsError",
        }
        self.assertEqual(get_attrs(point), told)
        self.assertEqual(dict(span.attributes or {}), told | {RUN_UID: "run-1"})
        self.assertEqual(tuple(span.events), ())
        self.assertEqual(point.count, 1)

    async def test_a_refusal_is_told_once_by_the_operation_refused(self) -> None:
        # checkout is open, so allowed itself: it ran what was refused
        shop = self.project.shop
        with self.assertRaises(OperationPermissionsError):
            await self.project.operations.run(
                shop.checkout, (PayParameters(5),), get_metadata(self.project, NOBODY)
            )

        spans = {span.name: span for span in get_spans(self.project)}
        self.assertEqual(sorted(spans), ["shop.checkout", "shop.pay"])
        self.assertEqual(get_attr(spans["shop.pay"], OUTCOME), "refused")
        self.assertEqual(get_attr(spans["shop.checkout"], OUTCOME), "failed")
        self.assertEqual(
            get_attr(spans["shop.checkout"], ERROR),
            "OperationPermissionsError",
        )
        outcomes = sorted(str(get_attrs(p)[OUTCOME]) for p in get_points(self.project))
        self.assertEqual(outcomes, ["failed", "refused"])

    async def test_a_refusal_told_is_not_kept(self) -> None:
        try:
            await self.project.operations.run(
                self.project.shop.pay,
                PayParameters(5),
                get_metadata(self.project, NOBODY),
            )
        except OperationPermissionsError as error:
            refusal = weakref.ref(error)
        gc.collect()

        self.assertIsNone(refusal())

    async def test_a_check_that_fails_otherwise_is_failed(self) -> None:
        shop = self.project.shop
        with self.assertRaises(LookupError):
            await self.project.operations.run(
                shop.no_permissions, None, get_metadata(self.project, PAYER)
            )

        span = get_span(self.project)
        point = get_point(self.project)
        self.assertEqual(span.name, "shop.no_permissions")
        self.assertEqual(get_attr(span, OUTCOME), "failed")
        self.assertEqual(get_attr(span, ERROR), "LookupError")
        self.assertEqual(get_attrs(point)[OUTCOME], "failed")

    async def test_the_group_runner_fails_by_the_errors_of_its_operations(self) -> None:
        shop = self.project.shop
        with self.assertRaises(ExceptionGroup):
            await self.project.operations.run(
                shop.run_checks, PayParameters(60), get_metadata(self.project, CASHIER)
            )

        spans = {str(get_attr(span, CLASS)): span for span in get_spans(self.project)}
        self.assertEqual(get_attr(spans["ChecksOperation"], OUTCOME), "failed")
        self.assertEqual(get_attr(spans["ChecksOperation"], ERROR), "ExceptionGroup")
        self.assertEqual(get_attr(spans["LimitOperation"], OUTCOME), "failed")
        self.assertEqual(get_attr(spans["LimitOperation"], ERROR), "LimitExceeded")
        self.assertEqual(get_attr(spans["PayOperation"], OUTCOME), "ok")


class GroupRefusalTestCase(ProjectTestCase):
    project = ProjectFixture(OTelShopProject)

    async def test_the_operation_refused_alone_is_told(self) -> None:
        shop = self.project.shop
        # the payer may pay, not read the stock: the limit is refused, pay not run
        with self.assertRaises(OperationPermissionsError):
            await self.project.operations.run_all_in_group(
                shop.checks, PayParameters(5), get_metadata(self.project, PAYER)
            )

        span = get_span(self.project)
        point = get_point(self.project)
        self.assertEqual(get_attr(span, CLASS), "LimitOperation")
        self.assertEqual(get_attr(span, OUTCOME), "refused")
        self.assertEqual(get_attrs(point)[CLASS], "LimitOperation")
        self.assertEqual(get_attrs(point)[OUTCOME], "refused")
        self.assertEqual(point.count, 1)

    async def test_a_subscriber_refused_is_told_and_the_others_run(self) -> None:
        shop = self.project.shop
        await self.project.operations.run_each_in_group(
            shop.ev_paid, Paid(5), get_metadata(self.project, PAYER)
        )

        outcomes = {
            str(get_attr(span, CLASS)): get_attr(span, OUTCOME)
            for span in get_spans(self.project)
        }
        self.assertEqual(
            outcomes, {"AuditOperation": "refused", "ReceiptOperation": "ok"}
        )


class SpanStatusTestCase(ProjectTestCase):
    project = ProjectFixture(OTelShopProject)

    async def test_the_status_is_error_for_a_failure_alone(self) -> None:
        shop = self.project.shop
        operations = self.project.operations
        task = asyncio.create_task(
            operations.run(shop.sleep, 30.0, get_metadata(self.project))
        )
        await asyncio.sleep(0.05)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await operations.run(shop.ping, None, get_metadata(self.project))
        await operations.run_safe(shop.broken, None, get_metadata(self.project))
        await operations.run_safe(
            shop.pay, PayParameters(5), get_metadata(self.project, NOBODY)
        )

        statuses = {
            get_attr(span, OUTCOME): span.status.status_code
            for span in get_spans(self.project)
        }
        self.assertEqual(sorted(statuses), ["cancelled", "failed", "ok", "refused"])
        self.assertEqual(statuses["failed"], StatusCode.ERROR)
        for outcome in ("ok", "refused", "cancelled"):
            with self.subTest(outcome):
                self.assertNotEqual(statuses[outcome], StatusCode.ERROR)

    async def test_a_span_holds_neither_event_nor_text_of_its_error(self) -> None:
        shop = self.project.shop
        await self.project.operations.run_safe(
            shop.broken, None, get_metadata(self.project)
        )
        await self.project.operations.run_safe(
            shop.pay, PayParameters(500), get_metadata(self.project)
        )

        spans = get_spans(self.project)
        self.assertEqual(len(spans), 2)
        for span in spans:
            with self.subTest(span.name):
                self.assertEqual(tuple(span.events), ())
                self.assertEqual(span.links, ())
                for value in iter_attrs(span):
                    self.assertNotIn(SECRET, str(value))
                    self.assertNotIn("Traceback", str(value))
                    self.assertNotIn("4111", str(value))
                self.assertFalse(
                    [key for key in (span.attributes or {}) if "exception" in key]
                )


class DurationTestCase(ProjectTestCase):
    project = ProjectFixture(ProbingProject)

    async def test_the_duration_is_not_of_the_check_of_the_caller(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(
            shop.pay, PayParameters(5), get_metadata(self.project, PAYER)
        )

        [span] = [s for s in get_spans(self.project) if s.name == "shop.pay"]
        self.assertIsNotNone(span.start_time and span.end_time)
        elapsed = get_elapsed(span)
        self.assertLess(elapsed, CHECK_TIME / 2)
        [point] = [
            p for p in get_points(self.project) if get_attrs(p)[NAME] == "shop.pay"
        ]
        self.assertLess(point.sum, CHECK_TIME / 2)

    async def test_a_run_refused_takes_no_time(self) -> None:
        shop = self.project.shop
        with self.assertRaises(OperationPermissionsError):
            await self.project.operations.run(
                shop.pay, PayParameters(5), get_metadata(self.project, NOBODY)
            )

        [span] = [s for s in get_spans(self.project) if s.name == "shop.pay"]
        elapsed = get_elapsed(span)
        self.assertLess(elapsed, CHECK_TIME / 2)
        [point] = [
            p for p in get_points(self.project) if get_attrs(p)[NAME] == "shop.pay"
        ]
        self.assertLess(point.sum, CHECK_TIME / 2)

    async def test_a_run_cancelled_in_its_check_is_cancelled(self) -> None:
        shop = self.project.shop
        task = asyncio.create_task(
            self.project.operations.run(
                shop.pay, PayParameters(5), get_metadata(self.project, PAYER)
            )
        )
        await asyncio.sleep(0.05)  # in the checker, that sleeps
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

        self.assertEqual(get_attr(get_span(self.project), OUTCOME), "cancelled")
        self.assertEqual(get_attrs(get_point(self.project))[OUTCOME], "cancelled")
