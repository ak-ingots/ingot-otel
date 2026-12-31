"""
Runs the project on its own::

    python -m ingot_otel
"""

import sys

from ingots.defaults.cli import CommandRunner
from ingots.defaults.logging import configure_startup_logging

from .project import OTelProject


def main() -> None:
    configure_startup_logging()
    sys.exit(CommandRunner(OTelProject).run())


if __name__ == "__main__":
    main()
