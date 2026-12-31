"""The operations of the defaults, measured by the runner of the addon."""

__all__ = ("OTelOperation", "OTelOperationsRunner", "OTelOperationsUnit")

from ingots.defaults.operations import OperationsUnit
from ingots.puer import Slot

from .operation import OTelOperation
from .runner import OTelOperationsRunner


class OTelOperationsUnit(OperationsUnit):
    """The unit of the operations, with :class:`OTelOperationsRunner`."""

    runner = Slot(OTelOperationsRunner)
