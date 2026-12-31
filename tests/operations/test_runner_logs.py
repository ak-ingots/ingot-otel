"""The id of the trace in the logs of an operation."""

import logging
import os
import re
from unittest import mock

from ingots.defaults.logging.context import get_log_context
from ingots.defaults.operations import OperationPermissionsError
from ingots.testing import ProjectFixture, ProjectTestCase

from .operations_fixtures import (
    NOBODY,
    PAYER,
    LogRecorder,
    OTelShopProject,
    PayParameters,
    PlainOTelShopProject,
    ProbingProject,
    get_metadata,
    get_span,
    get_spans,
)

TRACE_ID = "trace_id"
HEX32 = re.compile(r"[0-9a-f]{32}")


class TraceIdLogsTestCase(ProjectTestCase):
    project = ProjectFixture(OTelShopProject)

    async def test_the_log_context_of_the_operation_has_the_trace_of_its_span(
        self,
    ) -> None:
        shop = self.project.shop
        probe = await self.project.operations.run(
            shop.probe, None, get_metadata(self.project)
        )

        span = get_span(self.project)
        self.assertEqual(probe.context[TRACE_ID], probe.trace_id)
        self.assertEqual(probe.trace_id, format(span.context.trace_id, "032x"))
        self.assertRegex(str(probe.context[TRACE_ID]), HEX32)

    async def test_every_record_of_the_operation_has_it(self) -> None:
        shop = self.project.shop
        with LogRecorder() as recorder:
            probe = await self.project.operations.run(
                shop.probe, None, get_metadata(self.project)
            )

        runner = recorder.get_contexts("ingots.defaults.operations")
        own = recorder.get_contexts("tests.operations.operations_fixtures")
        self.assertTrue(runner, "the runner of ingots logged nothing: started")
        self.assertEqual(len(own), 1)
        for context in (*runner, *own):
            self.assertEqual(context[TRACE_ID], probe.trace_id)

    async def test_the_record_of_a_failure_has_it_too(self) -> None:
        shop = self.project.shop
        with LogRecorder() as recorder:
            await self.project.operations.run_safe(
                shop.broken, None, get_metadata(self.project)
            )

        span = get_span(self.project)
        failed = [
            record
            for record in recorder.records
            if record.name.startswith("ingots.defaults.operations")
            and "failed" in record.getMessage()
        ]
        self.assertTrue(failed)
        for record in failed:
            self.assertEqual(
                getattr(record, "cvars")[TRACE_ID],
                format(span.context.trace_id, "032x"),
            )

    async def test_after_the_run_the_context_is_as_before(self) -> None:
        shop = self.project.shop
        before = dict(get_log_context())
        await self.project.operations.run(shop.probe, None, get_metadata(self.project))
        await self.project.operations.run_safe(
            shop.broken, None, get_metadata(self.project)
        )
        with self.assertRaises(OperationPermissionsError):
            await self.project.operations.run(
                shop.pay, PayParameters(1), get_metadata(self.project, NOBODY)
            )

        self.assertEqual(dict(get_log_context()), before)
        self.assertNotIn(TRACE_ID, get_log_context())
        with LogRecorder() as recorder:
            logging.getLogger("after").info("after the run")
        [context] = recorder.get_contexts("after")
        self.assertNotIn(TRACE_ID, context)


class CheckerLogsTestCase(ProjectTestCase):
    project = ProjectFixture(ProbingProject)

    async def test_what_the_checker_logs_and_runs_is_not_in_the_trace(self) -> None:
        shop = self.project.shop
        with LogRecorder() as recorder:
            await self.project.operations.run(
                shop.pay, PayParameters(5), get_metadata(self.project, PAYER)
            )

        [pay] = [s for s in get_spans(self.project) if s.name == "shop.pay"]
        [ping] = [s for s in get_spans(self.project) if s.name == "shop.ping"]
        self.assertIsNone(ping.parent)
        self.assertNotEqual(ping.context.trace_id, pay.context.trace_id)
        [checker_context] = self.project.operations.checker.contexts
        self.assertNotIn(TRACE_ID, checker_context)
        [checking] = recorder.get_contexts("tests.operations.operations_fixtures")
        self.assertNotIn(TRACE_ID, checking)


class SdkDisabledTestCase(ProjectTestCase):
    # with no reader: one given to a provider cannot be given to another
    project = ProjectFixture(PlainOTelShopProject)

    async def test_with_the_sdk_disabled_there_is_none(self) -> None:
        with mock.patch.dict(os.environ, {"OTEL_SDK_DISABLED": "true"}):
            await self.project.otel._configure()
        probe = await self.project.operations.run(
            self.project.shop.probe, None, get_metadata(self.project)
        )

        self.assertNotIn(TRACE_ID, probe.context)
