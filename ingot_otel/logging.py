"""The logging of the project: the unit of the defaults with its loggers."""

__all__ = ("OTelLoggingUnit",)

import typing as t

from ingots.defaults.logging import LoggingUnit

if t.TYPE_CHECKING:
    from .project import OTelProject


class OTelLoggingUnit(LoggingUnit):
    """
    The logging unit, with the logger of the project and that of the SDK,
    which tells there of an export that failed, at ``OTEL_LOGGING_LEVEL``.
    """

    project: "OTelProject"

    @t.override
    def build_loggers(self) -> dict[str, dict[str, t.Any]]:
        configs = self.project.settings.configs
        loggers = super().build_loggers()
        for name in ("ingot_otel", "opentelemetry"):
            loggers[name] = {
                "level": configs.OTEL_LOGGING_LEVEL,
                "handlers": ["default"],
                "propagate": False,
            }
        return loggers
