"""
The settings of the project: its configs and the settings unit of the
defaults with them.
"""

__all__ = ("OTelConfigs", "OTelSettingsUnit")

import logging

from ingots.defaults.settings import SettingsUnit
from ingots.defaults.settings.configs import Configs, LogLevelConfig, StrConfig
from ingots.puer import Slot


class OTelConfigs(Configs):
    """The configs of the defaults and of the project."""

    OTEL_LOGGING_LEVEL = LogLevelConfig(logging.INFO)
    OTEL_SERVICE_NAME = StrConfig("")


class OTelSettingsUnit(SettingsUnit):
    """The settings unit, with :class:`OTelConfigs`."""

    configs = Slot(OTelConfigs)
