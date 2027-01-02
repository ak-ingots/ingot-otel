"""
A shop for the tests of OTLP: an operation, and the command that runs it.
Nothing here names OpenTelemetry, as the design asks of a command and its
unit.
"""

import enum
import typing as t

from ingots.defaults.cli import BaseOperationCommand, CliUnit, CommandsUnit
from ingots.defaults.operations import (
    BaseOperation,
    OperationMetadata,
    OperationsOwner,
    Permissions,
)
from ingots.puer import Factory, Slot, Unit

PONG: t.Final = "pong"


class Method(enum.StrEnum):
    CARD = "card"
    CASH = "cash"


class SoldAttrs(t.TypedDict):
    method: Method


class PingOperation(BaseOperation[None, str]):
    @t.override
    def _get_permissions(self) -> Permissions:
        return Permissions()

    @t.override
    async def _run(self, parameters: None, metadata: OperationMetadata) -> str:
        return PONG


class PlainShopUnit(OperationsOwner, Unit):
    """What a command needs: an operation, no telemetry of its own."""

    op_ping = Factory(PingOperation)


class ShopOwner(t.Protocol):
    @property
    def shop(self) -> PlainShopUnit: ...


class PingCommand(BaseOperationCommand[None, str]):
    project: ShopOwner  # type: ignore[assignment]

    @t.override
    def _get_operation(self) -> t.Any:
        return self.project.shop.op_ping

    @t.override
    async def _run(self) -> None:
        await self.run_operation(None)


class ShopCommands(CommandsUnit):
    ping = Slot(PingCommand)


class ShopCli(CliUnit):
    shop = Slot(ShopCommands)
