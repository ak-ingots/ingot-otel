"""The check of the attributes a class declares for a metric."""

__all__ = ("check_attrs",)

import enum
import typing as t

from opentelemetry.semconv.attributes.error_attributes import ERROR_TYPE


def check_attrs(name: str, attrs_cls: object) -> None:
    """
    :raises TypeError: ``attrs_cls`` is no typed dict, or one of its values is
        of another type than a ``Literal``, a ``StrEnum``, a ``bool`` or a
        union of them, or its key is told by the addon; ``name`` is the class
        that declares it.
    """
    if not t.is_typeddict(attrs_cls):
        raise TypeError(
            f"{name}: its attributes are of {attrs_cls!r}, not of a typed dict: "
            f"declare one, imported at run time and not quoted"
        )
    # A series is kept for each set of values: of a type of few of them alone.
    for key, kind in t.get_type_hints(attrs_cls).items():
        if key == ERROR_TYPE or key.startswith("ingots."):
            raise TypeError(f"{name}: the attribute {key!r} is told by the addon")
        if not _is_few(kind):
            raise TypeError(
                f"{name}: the attribute {key!r} is of {kind!r}: a metric keeps "
                f"a series for each value, so a Literal, a StrEnum or a bool; "
                f"anything else goes to the span or the log"
            )


def _is_few(kind: object) -> bool:
    if isinstance(kind, t.TypeAliasType):
        return _is_few(kind.__value__)
    if t.get_origin(kind) is t.Union:
        return all(_is_few(arg) for arg in t.get_args(kind))
    if t.get_origin(kind) is t.Literal or kind is bool:
        return True
    return isinstance(kind, type) and issubclass(kind, enum.StrEnum)
