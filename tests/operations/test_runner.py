import asyncio
import unittest

from ingots.defaults.operations import OperationPermissionsError
from ingots.testing import ProjectFixture, ProjectTestCase

from .operations_fixtures import (
    NOBODY,
    PONG,
    BrokenOperation,
    OTelShopProject,
    PayParameters,
    ShopOTelProject,
    get_metadata,
)


class CallerSeesAsWithoutTheAddonTestCase(ProjectTestCase):
    project = ProjectFixture(OTelShopProject)

    async def test_the_result_is_the_very_object(self) -> None:
        shop = self.project.shop
        result = await self.project.operations.run(
            shop.ping, None, get_metadata(self.project)
        )

        self.assertIs(result, PONG)

    async def test_the_error_is_the_very_object(self) -> None:
        shop = self.project.shop
        with self.assertRaises(ConnectionError) as raised:
            await self.project.operations.run(
                shop.broken, None, get_metadata(self.project)
            )

        self.assertIs(raised.exception, BrokenOperation.error)
        self.assertIsNone(raised.exception.__cause__)
        self.assertFalse(getattr(raised.exception, "__notes__", None))

    async def test_the_refusal_reaches_the_caller_as_it_is(self) -> None:
        shop = self.project.shop
        metadata = get_metadata(self.project, NOBODY, "run-7")
        with self.assertRaises(OperationPermissionsError) as raised:
            await self.project.operations.run(shop.pay, PayParameters(5), metadata)

        error = raised.exception
        self.assertIs(type(error), OperationPermissionsError)
        self.assertEqual(error.caller, NOBODY)
        self.assertEqual(error.run_uid, "run-7")
        self.assertIsNone(error.__cause__)
        self.assertFalse(getattr(error, "__notes__", None))

    async def test_the_cancellation_reaches_the_caller_as_one(self) -> None:
        shop = self.project.shop
        task = asyncio.create_task(
            self.project.operations.run(shop.sleep, 30.0, get_metadata(self.project))
        )
        await asyncio.sleep(0.05)
        task.cancel("stop")
        with self.assertRaises(asyncio.CancelledError) as raised:
            await task

        self.assertTrue(task.cancelled())
        self.assertEqual(raised.exception.args, ("stop",))


class BeforeConfigurationTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_an_operation_runs_as_without_the_addon(self) -> None:
        project = ShopOTelProject()
        shop = project.shop

        result = await project.operations.run(shop.probe, None, get_metadata(project))

        self.assertEqual(result.trace_id, "0" * 32)  # no span: the API's invalid one
        self.assertNotIn("trace_id", result.context)
        with self.assertRaises(ConnectionError) as raised:
            await project.operations.run(shop.broken, None, get_metadata(project))
        self.assertIs(raised.exception, BrokenOperation.error)
        self.assertIsNone(raised.exception.__context__)  # its traceback, unspoilt
        self.assertIs(
            await project.operations.run(shop.ping, None, get_metadata(project)), PONG
        )

    async def test_nothing_is_told_to_the_unit(self) -> None:
        project = ShopOTelProject()

        await project.operations.run(project.shop.ping, None, get_metadata(project))

        self.assertEqual(project.otel.exporter.get_finished_spans(), ())
        self.assertIsNone(project.otel.reader.get_metrics_data())
