"""Run by ``test_providers``: a project shut down, its reader and processor blocked."""

import asyncio

from ingots.defaults.cli import ProjectCliArgs
from ingots.testing import FIXTURE_CONFIGS

from .test_otel import BlockedBothUnit, get_project_cls


async def main() -> None:
    project = get_project_cls(BlockedBothUnit)()
    project.cli._cli_set_args(ProjectCliArgs(configs=tuple(FIXTURE_CONFIGS.items())))
    await project._configure()
    await project._do_shut_down()


if __name__ == "__main__":
    asyncio.run(main())
