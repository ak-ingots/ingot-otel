# ingot-otel

[OpenTelemetry](https://opentelemetry.io/) for
[Ingots](https://github.com/ak-ingots/ingots): the operations of an
application measured and traced.

**Status:** pre-alpha: the operations and the id of the trace in the logs;
next, the metrics of units and the server of `/metrics` for Prometheus.

<!-- Links must be absolute: this README also renders on PyPI. -->

## For Consumers

### Install

```sh
uv add "ingot-otel[otlp-grpc]"
```

The extras are the exporters of OTLP, `otlp-grpc` and `otlp-http`.

### Integrate

An application of Ingots has its own configs, settings, logging and project;
each takes the class of the addon among its bases, and the unit of
OpenTelemetry tells where the telemetry goes:

```python
# app/project.py
import typing as t
from collections.abc import Iterable

from ingot_otel import OTelProject, OTelUnit
from ingot_otel.logging import OTelLoggingUnit
from ingot_otel.settings import OTelConfigs, OTelSettingsUnit
from ingots.puer import Slot
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics.export import MetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.sdk.trace.export import BatchSpanProcessor


class AppConfigs(OTelConfigs):
    pass


class AppSettingsUnit(OTelSettingsUnit):
    configs = Slot(AppConfigs)


class AppLoggingUnit(OTelLoggingUnit):
    project: "AppProject"


class AppOTelUnit(OTelUnit):
    @t.override
    def _iter_metric_readers(self) -> Iterable[MetricReader]:
        yield PeriodicExportingMetricReader(OTLPMetricExporter())

    @t.override
    def _iter_span_processors(self) -> Iterable[SpanProcessor]:
        yield BatchSpanProcessor(OTLPSpanExporter())


class AppProject(OTelProject):
    env_configs_prefix = "APP"
    settings = Slot(AppSettingsUnit)
    logging = Slot(AppLoggingUnit)
    otel = Slot(AppOTelUnit)
```

With other addons, their classes join the same bases:
`class AppConfigs(OTelConfigs, AuthConfigs)`, and so on, as the
[addon guide](https://github.com/ak-ingots/ingots/blob/main/docs/defaults/addon.md)
of Ingots shows. Nothing of theirs changes: their operations are measured too.

The application runs through its own `__main__.py`:

```python
# app/__main__.py
import sys

from ingots.defaults.cli import CommandRunner
from ingots.defaults.logging import configure_startup_logging

from .project import AppProject

configure_startup_logging()
sys.exit(CommandRunner(AppProject).run())
```

```sh
uv run python -m app settings list    # the configs, OTEL_* among them
```

### What is told

Every operation, alone or in a group, is told by a span and a point of the
histogram `ingots.operation.duration`, in seconds:

| Attribute | Meaning |
|---|---|
| `ingots.operation.name` | the full name of the operation, `shop.pay`; that of the group for one run in it |
| `ingots.operation.class` | its class |
| `ingots.operation.outcome` | `ok`, `failed`, `refused` (its caller may not run it) or `cancelled` |
| `error.type` | the class of the error of one failed or refused, never its text |
| `ingots.run.uid` | the uid of the run, on the span alone |

The log records of a run hold its `trace_id`. With no reader and no
processor, the default, nothing is sent. A project shutting down waits for
the last export five seconds at most.

### Attributes of an operation

An operation tells attributes of its own, to its span and to the point of its
duration, beside those above: it inherits `OTelOperation`, alone or before
the operation it extends, and gives them from its parameters. Their values
are of few types, a `Literal`, a `StrEnum` or a `bool`, as a series is kept
for each; a class that declares another one, or a key of the addon, fails
when it is created. Its hook runs before the span, its time told nowhere:
read the parameters, no more. Its failing is a warning, and the operation
runs. A refused run has none.

```python
class PayOTelAttrs(t.TypedDict):
    method: t.Literal["card", "cash"]
    large: bool


class PayOperation(
    OTelOperation[PayParameters, Receipt, PayOTelAttrs], BasePayOperation
):
    @t.override
    def _get_otel_attrs(self, parameters: PayParameters) -> PayOTelAttrs:
        return {"method": parameters.method, "large": parameters.amount > 100}
```

`OTEL_CLASS` sets the class told as `ingots.operation.class`, for an
operation that replaces another and keeps its dashboards. It is of the class
setting it alone: one extending it is told by its own name.

### Configs

Set as environment variables with the prefix of the project
(`APP_OTEL_SERVICE_NAME`), in a `--configs-file` or with `--config`.

| Name | Default | Meaning |
|---|---|---|
| `OTEL_LOGGING_LEVEL` | `INFO` | the level of the loggers of the addon and of the SDK, `ingot_otel` and `opentelemetry` |
| `OTEL_SERVICE_NAME` | | the name of the service; empty, the SDK takes it from its own variables |

The exporters and the sampling are configured by the
[variables of OpenTelemetry](https://opentelemetry.io/docs/specs/otel/configuration/sdk-environment-variables/),
with no prefix: `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_TRACES_SAMPLER` and the
others.

## Development

Requires [uv](https://docs.astral.sh/uv/) and `make`; uv fetches the
interpreters it needs.

```sh
make                 # the target list
make check           # everything CI runs: lint, test, coverage, wheel-test, cl-check
make format          # isort, black
make all             # build the sdist and the wheel into dist/
```

- Every change users should know about adds a news fragment to `changelog.d/`
  (see [its README](https://github.com/ak-ingots/ingot-otel/blob/main/changelog.d/README.md)).
- A release is a pull request setting the version (`uv version X.Y.Z`) and
  collating the changelog (`make cl-build VERSION=X.Y.Z`), then the tag
  `vX.Y.Z` on `main`: the `release` workflow publishes the tested build to
  TestPyPI, tests it as installed from there, then
  publishes it to PyPI. Run by hand, it rehearses on TestPyPI only.
- The design is in
  [ingots-libs](https://github.com/ak-ingots/ingots-libs/tree/main/docs/design/otel).
