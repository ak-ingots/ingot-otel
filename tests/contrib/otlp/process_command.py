"""
Run by the tests of OTLP as a command of the command line: ``KIND shop ping``,
KIND being ``grpc``, ``http`` or ``plain``, the unit of OpenTelemetry the
project has. Neither the command nor its unit names OpenTelemetry.
"""

import os
import sys

from ingots.defaults.cli import CommandRunner
from ingots.puer import Slot

from ingot_otel import OTelProject, OTelUnit

from .otlp_shop import PlainShopUnit, ShopCli


def get_unit_cls(kind: str) -> type[OTelUnit]:
    if kind == "grpc":
        from ingot_otel.contrib.otlp.grpc import OTelOtlpGrpcUnit

        return OTelOtlpGrpcUnit
    if kind == "http":
        from ingot_otel.contrib.otlp.http import OTelOtlpHttpUnit

        return OTelOtlpHttpUnit
    return OTelUnit


class CommandProject(OTelProject):
    env_configs_prefix = "APP"
    cli = Slot(ShopCli)
    shop = Slot(PlainShopUnit)


if __name__ == "__main__":
    kind, *argv = sys.argv[1:]
    # the package of the tests strips the OTEL_* variables: the test passes
    # the address by another name, and the standard variable is set here
    os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = os.environ["TEST_OTLP_ENDPOINT"]

    class AppProject(CommandProject):
        otel = Slot(get_unit_cls(kind))

    sys.exit(CommandRunner(AppProject, argv).run())
