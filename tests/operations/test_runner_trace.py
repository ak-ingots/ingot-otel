"""The trace of the runs: who is the child of whom."""

from ingots.testing import ProjectFixture, ProjectTestCase

from .operations_fixtures import (
    CASHIER,
    STAFF,
    OTelShopProject,
    Paid,
    PayParameters,
    get_metadata,
    get_parent_id,
    get_spans,
)


class TraceTestCase(ProjectTestCase):
    project = ProjectFixture(OTelShopProject)

    async def test_an_operation_run_by_another_is_its_child(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(
            shop.checkout,
            (PayParameters(1), PayParameters(2)),
            get_metadata(self.project),
        )

        spans = get_spans(self.project)
        [checkout] = [span for span in spans if span.name == "shop.checkout"]
        pays = [span for span in spans if span.name == "shop.pay"]
        self.assertIsNone(checkout.parent)
        self.assertEqual(len(pays), 2)
        for pay in pays:
            self.assertEqual(get_parent_id(pay), checkout.context.span_id)
            self.assertEqual(pay.context.trace_id, checkout.context.trace_id)

    async def test_the_operations_of_a_group_are_children_of_its_runner(self) -> None:
        shop = self.project.shop
        await self.project.operations.run(
            shop.run_checks, PayParameters(5), get_metadata(self.project, CASHIER)
        )

        spans = get_spans(self.project)
        [runner] = [span for span in spans if span.name == "shop.run_checks"]
        members = [span for span in spans if span.name == "shop.checks"]
        self.assertEqual(len(members), 2)
        for member in members:
            self.assertEqual(get_parent_id(member), runner.context.span_id)
            self.assertEqual(member.context.trace_id, runner.context.trace_id)

    async def test_a_subscriber_is_in_the_trace_of_the_operation_that_published(
        self,
    ) -> None:
        shop = self.project.shop
        await self.project.operations.run(
            shop.publish, Paid(5), get_metadata(self.project, STAFF)
        )
        await self.project.events.join()

        spans = get_spans(self.project)
        [publisher] = [span for span in spans if span.name == "shop.publish"]
        subscribers = [span for span in spans if span.name == "shop.ev_paid"]
        self.assertEqual(len(subscribers), 2)
        for subscriber in subscribers:
            self.assertEqual(subscriber.context.trace_id, publisher.context.trace_id)

    async def test_two_runs_apart_are_two_traces(self) -> None:
        shop = self.project.shop
        for _ in range(2):
            await self.project.operations.run(
                shop.ping, None, get_metadata(self.project)
            )

        first, second = get_spans(self.project)
        self.assertIsNone(first.parent)
        self.assertIsNone(second.parent)
        self.assertNotEqual(first.context.trace_id, second.context.trace_id)
