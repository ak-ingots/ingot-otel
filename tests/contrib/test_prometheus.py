"""The metrics pulled by Prometheus: the exporter and the server of its own."""

import asyncio
import errno
import pathlib
import socket
import subprocess
import sys
import typing as t
import unittest

from ingots.puer import Component, Slot, UserError

from ingot_otel import OTelUnit
from ingot_otel.otel import OTelMetricsExporter

import tests
from .otlp.otlp_fixtures import get_free_port, run_project
from .prometheus_fixtures import (
    DURATION,
    HOST,
    PORT,
    SOLD,
    fetch,
    get_project_cls,
    get_values,
    patch_env,
    sell,
)

ROOT_DIR = pathlib.Path(tests.__file__).parent.parent
VARIABLE = "OTEL_EXPORTER_PROMETHEUS_PORT"
LINUX = unittest.skipUnless(
    sys.platform == "linux", "127.0.0.2 is an address of its own on Linux alone"
)


class ServerTestCase(unittest.IsolatedAsyncioTestCase):
    async def serve(
        self, work: t.Callable[[t.Any], t.Awaitable[None]], **env: str | None
    ) -> None:
        values: dict[str, str | None] = {HOST: "127.0.0.1", PORT: "0", **env}
        with patch_env(**values):
            await run_project(get_project_cls(), work)

    async def test_nothing_listens_until_the_component_is_configured(self) -> None:
        port = get_free_port()

        async def work(project: t.Any) -> None:
            with self.assertRaises(ConnectionRefusedError):
                fetch(port)
            await project.prometheus
            self.assertEqual(fetch(port)[0], 200)

        await self.serve(work, **{PORT: str(port)})

    async def test_it_tells_the_operations_and_the_metrics_counted_before_it_started(
        self,
    ) -> None:
        async def work(project: t.Any) -> None:
            await sell(project, 2)
            await project.prometheus
            status, body = fetch(project.prometheus.port)
            self.assertEqual(status, 200)
            self.assertEqual(get_values(body, SOLD), [2.0])
            self.assertEqual(get_values(body, DURATION), [2.0])

        await self.serve(work)

    async def test_it_tells_what_is_counted_after_it_started_too(self) -> None:
        async def work(project: t.Any) -> None:
            await project.prometheus
            await sell(project)
            self.assertEqual(get_values(fetch(project.prometheus.port)[1], SOLD), [1.0])
            await sell(project)
            self.assertEqual(get_values(fetch(project.prometheus.port)[1], SOLD), [2.0])

        await self.serve(work)

    async def test_after_the_shutdown_the_port_is_free(self) -> None:
        ports: list[int] = []

        async def work(project: t.Any) -> None:
            await project.prometheus
            ports.append(project.prometheus.port)
            self.assertEqual(fetch(ports[0])[0], 200)

        await self.serve(work)

        with self.assertRaises(ConnectionRefusedError):
            fetch(ports[0])
        with socket.socket() as sock:
            # as a server starting again would: a closed connection lingers
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", ports[0]))

    def test_the_process_ends_after_the_shutdown(self) -> None:
        try:
            done = subprocess.run(
                [sys.executable, "-m", "tests.contrib.process_prometheus"],
                cwd=ROOT_DIR,
                capture_output=True,
                text=True,
                timeout=60,
            )
        except subprocess.TimeoutExpired:
            self.fail("the process did not end")
        self.assertEqual(done.returncode, 0, done.stderr)
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", int(done.stdout.split()[-1])))

    async def test_the_port_is_that_of_the_variable(self) -> None:
        port = get_free_port()

        async def work(project: t.Any) -> None:
            await project.prometheus
            self.assertEqual(project.prometheus.port, port)
            self.assertEqual(fetch(port)[0], 200)

        await self.serve(work, **{PORT: str(port)})

    async def test_the_port_of_0_is_one_the_system_chose(self) -> None:
        async def work(project: t.Any) -> None:
            await project.prometheus
            self.assertGreater(project.prometheus.port, 0)
            self.assertEqual(fetch(project.prometheus.port)[0], 200)

        await self.serve(work, **{PORT: "0"})

    @LINUX
    async def test_the_host_is_that_of_the_variable(self) -> None:
        async def work(project: t.Any) -> None:
            await project.prometheus
            port = project.prometheus.port
            self.assertEqual(fetch(port, host="127.0.0.2")[0], 200)
            with self.assertRaises(ConnectionRefusedError):
                fetch(port, host="127.0.0.1")

        await self.serve(work, **{HOST: "127.0.0.2"})

    @LINUX
    async def test_by_default_it_listens_on_localhost_alone(self) -> None:
        async def work(project: t.Any) -> None:
            await project.prometheus
            with self.assertRaises(ConnectionRefusedError):
                fetch(project.prometheus.port, host="127.0.0.2")

        await self.serve(work, **{HOST: None})

    async def test_with_no_host_or_an_empty_one_it_is_localhost(self) -> None:
        for host in (None, ""):
            with self.subTest(host=host):

                async def work(project: t.Any) -> None:
                    await project.prometheus
                    status, _ = fetch(project.prometheus.port, host="localhost")
                    self.assertEqual(status, 200)

                await self.serve(work, **{HOST: host})

    async def test_with_no_port_or_an_empty_one_it_is_9464(self) -> None:
        for port in (None, ""):
            with self.subTest(port=port):

                async def work(project: t.Any) -> None:
                    try:
                        await project.prometheus
                    except OSError:
                        self.skipTest("9464 of the host is taken")
                    self.assertEqual(project.prometheus.port, 9464)

                await self.serve(work, **{PORT: port})

    async def test_a_value_that_is_no_port_is_a_user_error_naming_the_variable(
        self,
    ) -> None:
        for value in ("abc", "80x", "1.5", "-1", "65536"):
            with self.subTest(value):

                async def work(project: t.Any) -> None:
                    with self.assertRaises(UserError) as caught:
                        await project.prometheus
                    self.assertIn(VARIABLE, str(caught.exception))

                await self.serve(work, **{PORT: value})

    async def test_it_gives_the_metrics_at_get_alone(self) -> None:
        async def work(project: t.Any) -> None:
            await project.prometheus
            port = project.prometheus.port
            self.assertEqual(fetch(port, method="GET")[0], 200)
            self.assertEqual(fetch(port, method="POST")[0], 405)

        await self.serve(work)

    async def test_it_answers_while_the_other_servers_shut_down(self) -> None:
        bodies: list[str] = []

        class OtherServer(Component):
            project: t.Any

            @t.override
            async def _shut_down(self) -> None:
                bodies.append(fetch(self.project.prometheus.port)[1])

        class BothProject(get_project_cls()):  # type: ignore[misc]
            other = Slot(OtherServer)

        async def work(project: t.Any) -> None:
            await project.prometheus
            await project.other
            await sell(project)

        with patch_env(**{HOST: "127.0.0.1", PORT: "0"}):
            await run_project(BothProject, work)
        self.assertEqual(get_values(bodies[0], SOLD), [1.0])

    async def test_requests_at_once_each_get_all_the_metrics(self) -> None:
        async def work(project: t.Any) -> None:
            await sell(project, 3)
            await project.prometheus
            port = project.prometheus.port
            replies = await asyncio.gather(
                *(asyncio.to_thread(fetch, port) for _ in range(20))
            )
            for status, body in replies:
                self.assertEqual(status, 200)
                self.assertEqual(get_values(body, SOLD), [3.0])
                self.assertEqual(get_values(body, DURATION), [3.0])

        await self.serve(work)

    async def test_two_projects_in_a_process_do_not_mix_their_metrics(self) -> None:
        async def work_first(first: t.Any) -> None:
            async def work_second(second: t.Any) -> None:
                await sell(first, 2)
                await sell(second, 1)
                await first.prometheus
                await second.prometheus
                self.assertNotEqual(first.prometheus.port, second.prometheus.port)
                body = fetch(first.prometheus.port)[1]
                self.assertEqual(get_values(body, SOLD), [2.0])
                body = fetch(second.prometheus.port)[1]
                self.assertEqual(get_values(body, SOLD), [1.0])

            await run_project(get_project_cls(), work_second)

        await self.serve(work_first)


class RefusalTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_a_project_whose_metrics_go_elsewhere_is_a_type_error(
        self,
    ) -> None:
        class OtherExporter(OTelMetricsExporter):
            pass

        class OtherUnit(OTelUnit):
            metrics_exporter = Slot(OtherExporter)

        for unit_cls in (OTelUnit, OtherUnit):
            with self.subTest(unit_cls.__name__):

                async def work(project: t.Any) -> None:
                    place = project.otel.metrics_exporter.full_name
                    with self.assertRaises(TypeError) as caught:
                        await project.prometheus
                    self.assertIn(place, str(caught.exception))
                    self.assertIn("metrics_exporter", place)

                with patch_env(**{HOST: "127.0.0.1", PORT: "0"}):
                    await run_project(get_project_cls(unit_cls), work)

    async def test_a_port_taken_fails_the_start_with_what_the_system_says(
        self,
    ) -> None:
        async def work(project: t.Any) -> None:
            with self.assertRaises(OSError) as caught:
                await project.prometheus
            self.assertEqual(caught.exception.errno, errno.EADDRINUSE)

        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen()
            env = {HOST: "127.0.0.1", PORT: str(taken.getsockname()[1])}
            with patch_env(**env):
                await run_project(get_project_cls(), work)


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

    def test_the_package_imports_neither_the_exporter_of_prometheus_nor_its_client(
        self,
    ) -> None:
        code = (
            "import sys, ingot_otel;"
            "print([m for m in sys.modules if m.split('.')[0] == 'prometheus_client'"
            " or m.startswith(('opentelemetry.exporter.prometheus',"
            " 'ingot_otel.contrib.prometheus'))])"
        )

        self.assertEqual(self.run_python("-c", code), "[]")

    def test_the_module_needs_no_exporter_of_otlp(self) -> None:
        out = self.run_python(
            "-m",
            "tests.contrib.otlp.process_import",
            "opentelemetry.exporter.otlp",
            "ingot_otel.contrib.prometheus",
        )

        self.assertEqual(out, "ok")
