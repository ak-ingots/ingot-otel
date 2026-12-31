"""The metrics of a unit: the slots declaring them, the instruments they give."""

__all__ = ("OTelCounter", "OTelCounterSlot", "OTelHistogram", "OTelHistogramSlot")

import abc
import typing as t
import weakref
from collections.abc import Callable, Mapping, Sequence

from ingots.defaults.settings.configs import get_config
from ingots.puer.slots.base import BaseSlot
from opentelemetry.metrics import Meter

from .attrs import check_attrs
from .otel import OTelUnit
from .settings import OTelBucketsConfig, get_buckets

if t.TYPE_CHECKING:
    from ingots.puer import Entity

    from .project import OTelProject

type _Tell = Callable[[float, Mapping[str, t.Any] | None], None]


class _BaseInstrument:
    """
    The instrument of a unit, one for its life. Until its project is
    configured it tells nothing; its first call after, or its creation if the
    project is configured by then, binds it to the instrument of the SDK, and
    every call after it is the call of that.
    """

    def __init__(
        self, slot: "_BaseMetricSlot[t.Any, t.Any]", project: "OTelProject"
    ) -> None:
        self._slot = slot
        self._project = weakref.ref(project)
        self._tell: _Tell = self._tell_first

    def _bind(self) -> _Tell | None:
        project = self._project()
        if project is None:
            return None
        try:
            meter = project.otel.meter
        except AttributeError:  # not configured
            return None
        tell = self._slot._create_tell(project, meter)
        self._tell = tell
        return tell

    def _tell_first(self, value: float, attrs: Mapping[str, t.Any] | None) -> None:
        if (tell := self._bind()) is not None:
            tell(value, attrs)


class OTelCounter[AttrsType](_BaseInstrument):
    """A counter of a unit: :meth:`add` takes the attributes it declares."""

    @t.overload
    def add(self: "OTelCounter[None]", amount: float) -> None: ...

    @t.overload
    def add(self, amount: float, attrs: AttrsType) -> None: ...

    def add(self, amount: float, attrs: t.Any = None) -> None:
        """Adds ``amount``, never negative, to the point of ``attrs``."""
        self._tell(amount, attrs)


class OTelHistogram[AttrsType](_BaseInstrument):
    """A histogram of a unit: :meth:`record` takes the attributes it declares."""

    @t.overload
    def record(self: "OTelHistogram[None]", value: float) -> None: ...

    @t.overload
    def record(self, value: float, attrs: AttrsType) -> None: ...

    def record(self, value: float, attrs: t.Any = None) -> None:
        """Records ``value`` in the point of ``attrs``."""
        self._tell(value, attrs)


class _BaseMetricSlot[AttrsType, InstrumentType: _BaseInstrument](BaseSlot[t.Any]):
    """
    A metric declared on a unit, its attributes checked as the class is
    created. Its name is given, not made of the place of the unit: dashboards
    and alerts are written against it, so a unit moved keeps it.
    """

    def __init__(
        self, name: str, attrs_cls: object, unit: str, description: str
    ) -> None:
        if attrs_cls is not None:
            check_attrs(name, attrs_cls)
        # `_name` is that of the slot on its class
        self._metric_name, self._attrs_cls = name, attrs_cls
        self._unit, self._description = unit, description

    @t.override
    def __repr__(self) -> str:
        _, *declared = self._get_signature()
        return f"{type(self).__qualname__}({', '.join(map(repr, declared))})"

    @t.overload
    def __get__(self, obj: None, owner: type) -> t.Self: ...

    @t.overload
    def __get__(self, obj: "Entity", owner: type) -> InstrumentType: ...

    @t.final
    def __get__(self, obj: "Entity | None", owner: type) -> t.Self | InstrumentType:
        if obj is None:
            return self
        try:
            instrument: InstrumentType = obj.__dict__[self._key]
        except KeyError:
            project = obj.project
            if not isinstance(getattr(project, "otel", None), OTelUnit):
                raise TypeError(
                    f"{type(obj).__qualname__}.{self._name}: a metric needs a "
                    f"project of OTelProject, or with its unit otel, not "
                    f"{type(project).__qualname__}"
                ) from None
            created = self._create_instrument(t.cast("OTelProject", project))
            created._bind()
            # The one of another thread, if it was the first.
            instrument = obj.__dict__.setdefault(self._key, created)
        return instrument

    @t.override
    def _joins(self, base: BaseSlot[t.Any]) -> bool:
        return (
            self._get_signature()
            == t.cast(_BaseMetricSlot[t.Any, t.Any], base)._get_signature()
        )

    def _get_signature(self) -> tuple[object, ...]:
        return (
            type(self),
            self._metric_name,
            self._attrs_cls,
            self._unit,
            self._description,
        )

    @abc.abstractmethod
    def _create_instrument(self, project: "OTelProject") -> InstrumentType:
        raise NotImplementedError(f"{type(self).__qualname__}._create_instrument")

    @abc.abstractmethod
    def _create_tell(self, project: "OTelProject", meter: Meter) -> _Tell:
        raise NotImplementedError(f"{type(self).__qualname__}._create_tell")


class OTelCounterSlot[AttrsType](_BaseMetricSlot[AttrsType, OTelCounter[AttrsType]]):
    """
    A counter on a unit of a project with :class:`OTelUnit`, by convention
    ``mt_paid = OTelCounterSlot("shop.payments", PaidOTelAttrs)``;
    ``AttrsType`` is a typed dict of values of few types, none if it declares no
    attributes.
    """

    @t.overload
    def __init__(
        self: "OTelCounterSlot[None]",
        name: str,
        *,
        unit: str = ...,
        description: str = ...,
    ) -> None: ...

    @t.overload
    def __init__(
        self,
        name: str,
        attrs_cls: type[AttrsType],
        *,
        unit: str = ...,
        description: str = ...,
    ) -> None: ...

    def __init__(
        self,
        name: str,
        attrs_cls: object = None,
        *,
        unit: str = "1",
        description: str = "",
    ) -> None:
        super().__init__(name, attrs_cls, unit, description)

    @t.override
    def _create_instrument(self, project: "OTelProject") -> OTelCounter[AttrsType]:
        return OTelCounter(self, project)

    @t.override
    def _create_tell(self, project: "OTelProject", meter: Meter) -> _Tell:
        return meter.create_counter(
            self._metric_name, self._unit, self._description
        ).add


class OTelHistogramSlot[AttrsType](
    _BaseMetricSlot[AttrsType, OTelHistogram[AttrsType]]
):
    """
    A histogram on a unit of a project with :class:`OTelUnit`.
    ``buckets`` are its bounds, or the config of them, an attribute of a class
    of configs the project joins, its value there read once it is configured.
    """

    @t.overload
    def __init__(
        self: "OTelHistogramSlot[None]",
        name: str,
        *,
        buckets: Sequence[float] | OTelBucketsConfig,
        unit: str = ...,
        description: str = ...,
    ) -> None: ...

    @t.overload
    def __init__(
        self,
        name: str,
        attrs_cls: type[AttrsType],
        *,
        buckets: Sequence[float] | OTelBucketsConfig,
        unit: str = ...,
        description: str = ...,
    ) -> None: ...

    def __init__(
        self,
        name: str,
        attrs_cls: object = None,
        *,
        buckets: object,
        unit: str = "1",
        description: str = "",
    ) -> None:
        super().__init__(name, attrs_cls, unit, description)
        self._buckets = (
            buckets
            if isinstance(buckets, OTelBucketsConfig)
            else get_buckets(name, buckets)
        )

    @t.override
    def _get_signature(self) -> tuple[object, ...]:
        return *super()._get_signature(), self._buckets

    @t.override
    def _create_instrument(self, project: "OTelProject") -> OTelHistogram[AttrsType]:
        return OTelHistogram(self, project)

    @t.override
    def _create_tell(self, project: "OTelProject", meter: Meter) -> _Tell:
        buckets = self._buckets
        if isinstance(buckets, OTelBucketsConfig):
            buckets = self._get_config_buckets(project, buckets)
        return meter.create_histogram(
            self._metric_name,
            self._unit,
            self._description,
            explicit_bucket_boundaries_advisory=buckets,
        ).record

    def _get_config_buckets(
        self, project: "OTelProject", config: OTelBucketsConfig
    ) -> tuple[float, ...]:
        # By its name: the configs of the application may declare it again.
        configs = project.settings.configs
        try:
            own = get_config(type(configs), config.name)
        except KeyError:
            own = None
        if not isinstance(own, OTelBucketsConfig):
            raise TypeError(
                f"{self._metric_name}: no config {config.name} of OTelBucketsConfig in "
                f"{type(configs).__qualname__}"
            )
        return own.get_value(configs)
