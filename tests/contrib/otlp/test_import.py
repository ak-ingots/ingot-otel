"""The extras are apart: each module needs its own exporter and no other."""

import pathlib
import subprocess
import sys
import unittest

import tests

ROOT_DIR = pathlib.Path(tests.__file__).parent.parent
GRPC = "opentelemetry.exporter.otlp.proto.grpc"
HTTP = "opentelemetry.exporter.otlp.proto.http"
GRPC_MODULE = "ingot_otel.contrib.otlp.grpc"
HTTP_MODULE = "ingot_otel.contrib.otlp.http"


class ImportTestCase(unittest.TestCase):
    def run_python(self, *argv: str) -> str:
        done = subprocess.run(
            [sys.executable, *argv],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def import_without(self, blocked: str, module: str) -> str:
        return self.run_python(
            "-m", "tests.contrib.otlp.process_import", blocked, module
        )

    def test_the_package_imports_no_exporter_of_otlp(self) -> None:
        code = (
            "import sys, ingot_otel;"
            "print([m for m in sys.modules if m.startswith('opentelemetry.exporter')])"
        )

        self.assertEqual(self.run_python("-c", code), "[]")

    def test_the_module_of_grpc_needs_no_exporter_of_http(self) -> None:
        self.assertEqual(self.import_without(HTTP, GRPC_MODULE), "ok")

    def test_the_module_of_http_needs_no_exporter_of_grpc(self) -> None:
        self.assertEqual(self.import_without(GRPC, HTTP_MODULE), "ok")

    def test_the_module_of_grpc_without_its_exporter_raises_import_error(
        self,
    ) -> None:
        # the name of what failed: a module of ours missing would say its own
        self.assertEqual(self.import_without(GRPC, GRPC_MODULE), GRPC)

    def test_the_module_of_http_without_its_exporter_raises_import_error(
        self,
    ) -> None:
        self.assertEqual(self.import_without(HTTP, HTTP_MODULE), HTTP)

    def test_the_unit_of_opentelemetry_has_no_reader_nor_processor_still(
        self,
    ) -> None:
        # the exporters imported, none put in a slot: a project's unit sends nothing
        code = (
            f"import {GRPC_MODULE}, {HTTP_MODULE}\n"
            "from ingots.puer import Slot\n"
            "from ingot_otel import OTelProject, OTelUnit\n"
            "class P(OTelProject):\n"
            "    otel = Slot(OTelUnit)\n"
            "project = P()\n"
            "u = project.otel\n"
            "print(list(u._iter_metric_readers()), list(u._iter_span_processors()))\n"
        )

        self.assertEqual(self.run_python("-c", code), "[] []")
