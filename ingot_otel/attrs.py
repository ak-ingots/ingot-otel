"""The check of the attributes a class declares for a metric."""

__all__ = ("OTelBounded", "check_attrs")

import enum
import typing as t

from opentelemetry.semconv.attributes.error_attributes import ERROR_TYPE

# The promise of who declares the attribute that its values are few, where the
# type cannot tell them: the templates of the routes, never a path.
type OTelBounded[ValueType: (str, int)] = ValueType


def check_attrs(name: str, attrs_cls: object, *, is_operation: bool = False) -> None:
    """
    :raises TypeError: ``attrs_cls`` is no typed dict, or one of its values is
        of another type than a ``Literal``, a ``StrEnum``, a ``bool``, an
        :data:`OTelBounded` or a union of them, or its key is told by the
        addon, ``error.type`` for an operation alone; ``name`` is what
        declares it, a class or a metric.
    """
    if not t.is_typeddict(attrs_cls):
        raise TypeError(
            f"{name}: its attributes are of {attrs_cls!r}, not of a typed dict: "
            f"declare one, imported at run time and not quoted"
        )
    # A series is kept for each set of values: of a type of few of them alone.
    for key, kind in t.get_type_hints(attrs_cls).items():
        if key.startswith("ingots.") or (is_operation and key == ERROR_TYPE):
            raise TypeError(f"{name}: the attribute {key!r} is told by the addon")
        if not _is_few(kind):
            raise TypeError(
                f"{name}: the attribute {key!r} is of {kind!r}: a metric keeps "
                f"a series for each value, so a Literal, a StrEnum, a bool, or "
                f"OTelBounded[str] if its values are few all the same; "
                f"anything else goes to the span or the log"
            )


def _is_few(kind: object) -> bool:
    if t.get_origin(kind) is OTelBounded:
        return t.get_args(kind)[0] in (str, int)
    if isinstance(kind, t.TypeAliasType):
        return _is_few(kind.__value__)
    if t.get_origin(kind) is t.Union:
        return all(_is_few(arg) for arg in t.get_args(kind))
    if t.get_origin(kind) is t.Literal or kind is bool:
        return True
    return isinstance(kind, type) and issubclass(kind, enum.StrEnum)
