"""The project: what an application starts, or inherits from."""

__all__ = ("OTelProject",)

import typing as t

from ingots.defaults import Project
from ingots.puer import Slot

from .logging import OTelLoggingUnit
from .operations import OTelOperationsUnit
from .otel import OTelUnit
from .settings import OTelSettingsUnit


class OTelProject(Project):
    """
    The project of the defaults with the settings and the logging units of
    its own, :class:`OTelSettingsUnit` and :class:`OTelLoggingUnit`, the
    operations measured by :class:`OTelOperationsUnit`, and the unit of
    OpenTelemetry, :class:`OTelUnit`, configured with the project.
    """

    # env_configs_prefix is inherited from the project it extends
    settings = Slot(OTelSettingsUnit)
    logging = Slot(OTelLoggingUnit)
    operations = Slot(OTelOperationsUnit)
    otel = Slot(OTelUnit)

    @t.override
    async def _configure(self) -> None:
        await super()._configure()
        await self.otel
