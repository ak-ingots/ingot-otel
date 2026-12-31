"""
Run by ``test_providers`` in a process of its own, where no provider is set
yet: the tests of a process share the providers the first project sets.
"""

import unittest

from ingots.testing import ProjectFixture, ProjectTestCase
from opentelemetry import metrics, trace

from ..operations.operations_fixtures import (
    OTelShopProject,
    get_metadata,
    get_spans,
)


class TwoProjectsTestCase(ProjectTestCase):
    first = ProjectFixture(OTelShopProject)
    second = ProjectFixture(OTelShopProject)

    async def test_a_library_on_the_api_is_told_to_the_first_unit(self) -> None:
        with trace.get_tracer("library").start_as_current_span("library.call"):
            pass
        metrics.get_meter("library").create_counter("library.calls").add(1)

        self.assertEqual(
            [span.name for span in get_spans(self.first)], ["library.call"]
        )
        data = self.first.otel.reader.get_metrics_data()
        names = [
            metric.name
            for resource in (data.resource_metrics if data else ())
            for scope in resource.scope_metrics
            for metric in scope.metrics
        ]
        self.assertEqual(names, ["library.calls"])

    async def test_the_second_project_measures_by_its_own_providers(self) -> None:
        await self.second.operations.run(
            self.second.shop.ping, None, get_metadata(self.second)
        )

        self.assertEqual([s.name for s in get_spans(self.second)], ["shop.ping"])
        self.assertEqual(get_spans(self.first), ())


if __name__ == "__main__":
    unittest.main()
