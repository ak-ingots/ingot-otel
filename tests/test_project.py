import contextlib
import io
import logging
import runpy
from unittest import mock

from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_otel import OTelProject
from ingot_otel.operations import OTelOperationsRunner

from .operations.operations_fixtures import (
    OTelShopProject,
    PayParameters,
    ShopOTelProject,
    get_metadata,
    get_point,
    get_span,
)


class OTelProjectTestCase(ProjectTestCase):
    project = ProjectFixture(
        OTelProject,
        configs={"OTEL_LOGGING_LEVEL": "debug"},
    )

    def test_the_configs_are_read(self) -> None:
        configs = self.project.settings.configs
        self.assertEqual(configs.OTEL_LOGGING_LEVEL, logging.DEBUG)

    def test_the_logger_has_its_level(self) -> None:
        loggers = self.project.logging.build_loggers()
        for name in ("ingot_otel", "opentelemetry"):
            self.assertEqual(loggers[name]["level"], logging.DEBUG)

    def test_the_project_is_run(self) -> None:
        out = io.StringIO()
        with (
            mock.patch("sys.argv", ["project", "--help"]),
            # the logging of the test run stays as it is
            mock.patch("ingots.defaults.logging.configure_startup_logging"),
            contextlib.redirect_stdout(out),
            self.assertRaises(SystemExit) as raised,
        ):
            runpy.run_module("ingot_otel", run_name="__main__")
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("usage", out.getvalue())


class JoiningTestCase(ProjectTestCase):
    otel_first = ProjectFixture(OTelShopProject)
    shop_first = ProjectFixture(ShopOTelProject)

    async def test_the_addon_is_joined_by_its_bases_in_either_order(self) -> None:
        for name, project in (
            ("OTelProject first", self.otel_first),
            ("ShopProject first", self.shop_first),
        ):
            with self.subTest(name):
                shop = project.shop
                self.assertIsInstance(project.operations.runner, OTelOperationsRunner)

                result = await project.operations.run(
                    shop.pay, PayParameters(5), get_metadata(project)
                )

                self.assertEqual(result, 5)
                span = get_span(project)
                self.assertEqual(span.name, "shop.pay")
                point = get_point(project)
                self.assertEqual(point.count, 1)
