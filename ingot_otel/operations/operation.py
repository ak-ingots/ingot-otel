"""The operation that tells attributes of its own."""

__all__ = ("OTelOperation",)

import abc
import typing as t
from annotationlib import Format, get_annotations
from collections.abc import Iterable, Mapping

from ingots.defaults.operations import BaseOperation

from ..attrs import check_attrs


class OTelOperation[ParametersType, ResultType, AttrsType: Mapping[str, object]](
    BaseOperation[ParametersType, ResultType]
):
    """
    An operation telling attributes of its own, the base of a new one or
    beside that of one extended, ``class Pay(OTelOperation[Parameters,
    Receipt, PayOTelAttrs], PayBase)``: the span and the point of each run of it
    carry the attributes :meth:`_get_otel_attrs` gives, beside those of the
    addon. ``AttrsType`` is a typed dict of values of few types, checked when
    the class is created. ``OTEL_CLASS`` is the class told for the one that sets
    it, not for those extending it: a contrib sets that of the core.
    """

    OTEL_CLASS: t.ClassVar[str | None] = None

    @t.override
    @classmethod
    def __init_subclass__(cls, **kwargs: t.Any) -> None:
        super().__init_subclass__(**kwargs)
        for attrs_cls in _iter_attrs_classes(cls):
            check_attrs(cls.__qualname__, attrs_cls, is_operation=True)

    @abc.abstractmethod
    def _get_otel_attrs(self, parameters: ParametersType) -> AttrsType:
        """The attributes of a run with these parameters, never a refused one."""
        raise NotImplementedError(f"{type(self).__qualname__}._get_otel_attrs")


def _iter_attrs_classes(
    cls: type[OTelOperation[t.Any, t.Any, t.Any]],
) -> Iterable[object]:
    for base in cls.__dict__.get("__orig_bases__", ()):
        if t.get_origin(base) is OTelOperation:
            attrs_cls = t.get_args(base)[2]
            if not isinstance(attrs_cls, t.TypeVar):  # told by a subclass
                yield attrs_cls
    # A hook may give a wider typed dict than its base declares: mypy allows it.
    hook = cls.__dict__.get("_get_otel_attrs")
    if hook is not None:
        annotations = get_annotations(hook, format=Format.FORWARDREF)
        yield annotations.get("return")
