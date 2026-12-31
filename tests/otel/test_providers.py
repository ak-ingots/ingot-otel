"""The providers of the process: set by the first unit, each project its own."""

import pathlib
import subprocess
import sys
import unittest

import tests


class ProvidersOfTheProcessTestCase(unittest.TestCase):
    def test_the_libraries_on_the_api_reach_the_unit_and_a_second_project_has_its_own(
        self,
    ) -> None:
        # in a process of its own: the providers of this one are set long since
        root = pathlib.Path(tests.__file__).parent.parent
        run = subprocess.run(
            [sys.executable, "-m", "tests.otel.process_providers"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=60,
        )

        self.assertEqual(run.returncode, 0, run.stderr)

    def test_a_blocked_reader_does_not_hold_the_exit_of_the_process(self) -> None:
        root = pathlib.Path(tests.__file__).parent.parent
        subprocess.run(
            [sys.executable, "-m", "tests.otel.process_exit"],
            cwd=root,
            check=True,
            timeout=5,
        )
