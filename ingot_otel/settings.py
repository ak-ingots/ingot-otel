"""
The settings of the project: its configs, the settings unit of the defaults
with them, and the config of the buckets of a histogram.
"""

__all__ = ("OTelBucketsConfig", "OTelConfigs", "OTelSettingsUnit", "get_buckets")

import itertools
import json
import logging
import math
import numbers
import typing as t
from collections.abc import Sequence

from ingots.defaults.settings import SettingsUnit
from ingots.defaults.settings.configs import (
    BaseConfig,
    Configs,
    LogLevelConfig,
    StrConfig,
)
from ingots.puer import Slot


class OTelBucketsConfig(BaseConfig[tuple[float, ...]]):
    """
    The bounds of the buckets of a histogram, strictly ascending: ``10,100``
    or ``[10, 100]`` from a string, a list of numbers from a file.
    """

    def __init__(self, default: Sequence[float]) -> None:
        super().__init__(get_buckets(type(self).__qualname__, default))

    @t.override
    def validate(self, value: object) -> None:
        if not isinstance(value, tuple):
            raise TypeError(f"{self.name}: {value!r} is not a tuple")
        get_buckets(self.name, value)

    @t.override
    def format_value(self, value: tuple[float, ...]) -> str:
        return ",".join(str(int(b)) if b.is_integer() else repr(b) for b in value)

    @t.override
    def _parse(self, data: object) -> tuple[float, ...]:
        if isinstance(data, str):
            data = data.strip()
            try:
                if data.startswith("["):
                    data = json.loads(data)
                else:
                    data = [float(part) for part in data.split(",")]
            except ValueError as error:
                raise ValueError(
                    f"{self.name}: {data!r} is no bounds: {error}"
                ) from error
        if isinstance(data, (list, tuple)):
            return get_buckets(self.name, data)
        self._reject(data)


class OTelConfigs(Configs):
    """The configs of the defaults and of the project."""

    OTEL_LOGGING_LEVEL = LogLevelConfig(logging.INFO)
    OTEL_SERVICE_NAME = StrConfig("")


class OTelSettingsUnit(SettingsUnit):
    """The settings unit, with :class:`OTelConfigs`."""

    configs = Slot(OTelConfigs)


def get_buckets(label: str, bounds: object) -> tuple[float, ...]:
    """
    The bounds as a tuple of floats; ``label`` names what holds them.

    :raises TypeError: they are no sequence of numbers.
    :raises ValueError: they are none, not finite or not strictly ascending.
    """
    if isinstance(bounds, (str, bytes)) or not isinstance(bounds, Sequence):
        raise TypeError(f"{label}: {bounds!r} is not a sequence of numbers")
    for bound in bounds:
        if isinstance(bound, bool) or not isinstance(bound, numbers.Real):
            raise TypeError(f"{label}: the bound {bound!r} is not a number")
    try:
        floats = tuple(float(bound) for bound in bounds)
    except OverflowError:
        raise ValueError(f"{label}: {bounds!r} has a bound too large") from None
    if not floats or not all(math.isfinite(bound) for bound in floats):
        raise ValueError(f"{label}: {bounds!r} is empty or not finite")
    if any(a >= b for a, b in itertools.pairwise(floats)):
        raise ValueError(f"{label}: {bounds!r} is not strictly ascending")
    return floats
