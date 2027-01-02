"""
Run by ``test_prometheus``: a project with the server of Prometheus, served
on a port of the system and shut down; prints the port, and must end.
"""

import asyncio
import os

from .otlp.otlp_fixtures import run_project
from .prometheus_fixtures import get_project_cls, sell


async def main() -> None:
    # the package of the tests strips the OTEL_* variables: set here
    os.environ["OTEL_EXPORTER_PROMETHEUS_HOST"] = "127.0.0.1"
    os.environ["OTEL_EXPORTER_PROMETHEUS_PORT"] = "0"

    async def work(project: object) -> None:
        await sell(project)
        await getattr(project, "prometheus")
        print(getattr(project, "prometheus").port, flush=True)

    await run_project(get_project_cls(), work)


if __name__ == "__main__":
    asyncio.run(main())
