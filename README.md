# ingot-otel

[OpenTelemetry](https://opentelemetry.io/) for
[Ingots](https://github.com/ak-ingots/ingots): the operations of an
application measured and traced, the metrics of its units.

**Status:** pre-alpha: the operations, the id of the trace in the logs, the
metrics of units, all of it sent by OTLP, the metrics of a server given to
Prometheus.

<!-- Links must be absolute: this README also renders on PyPI. -->

## For Consumers

### Install

```sh
uv add "ingot-otel[otlp-grpc]"
```

The extras are the units sending by OTLP, `otlp-grpc` and `otlp-http`, and
`prometheus`, the metrics given to it.

### Integrate

An application of Ingots has its own configs, settings, logging and project;
each takes the class of the addon among its bases, and the unit of
OpenTelemetry tells where the telemetry goes:

```python
# app/project.py
from ingot_otel import OTelProject
from ingot_otel.contrib.otlp.grpc import OTelOtlpGrpcUnit
from ingot_otel.logging import OTelLoggingUnit
from ingot_otel.settings import OTelConfigs, OTelSettingsUnit
from ingots.puer import Slot


class AppConfigs(OTelConfigs):
    pass


class AppSettingsUnit(OTelSettingsUnit):
    configs = Slot(AppConfigs)


class AppLoggingUnit(OTelLoggingUnit):
    project: "AppProject"


class AppProject(OTelProject):
    env_configs_prefix = "APP"
    settings = Slot(AppSettingsUnit)
    logging = Slot(AppLoggingUnit)
    otel = Slot(OTelOtlpGrpcUnit)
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

The unit sends to a collector at `OTEL_EXPORTER_OTLP_ENDPOINT`, by default
`http://localhost:4317`. The scheme is needed: `http://` is without TLS, an
address with none is taken for one with it. `OTelOtlpHttpUnit` of
`ingot_otel.contrib.otlp.http` sends by HTTP, by default to
`http://localhost:4318`; it adds `/v1/metrics` and `/v1/traces` to the address
itself. Each has two slots, `metrics_exporter` and `traces_exporter`, replaced
apart; those of `OTelUnit` send nothing. An exporter of your own extends
`OTelMetricsExporter`, its readers by `_iter_readers`, or `OTelTracesExporter`,
its processors by `_iter_processors`, both of `ingot_otel.otel`.

With no collector, on the host of a developer, set `OTEL_SDK_DISABLED=true`:
else a command may wait for it five seconds as it ends.

### Metrics of a server, pulled by Prometheus

A command pushes, as it ends before Prometheus comes. A server lives long, and
Prometheus may ask it: another project, that of the server, inherits that of
the commands and changes where the metrics go, the traces pushed still. The
extra is `prometheus`:

```python
from ingot_otel.contrib.prometheus import OTelPrometheusExporter, OTelPrometheusServer


class AppServerOTelUnit(OTelOtlpGrpcUnit):
    metrics_exporter = Slot(OTelPrometheusExporter)


class AppServerProject(AppProject):
    otel = Slot(AppServerOTelUnit)
    prometheus = Slot(OTelPrometheusServer)
```

`OTelPrometheusServer` is a component, run with the other servers by an entry
of its own, `CommandRunner(AppServerProject)`:

```sh
python -m app.server components run-forever \
    --component grpc.servers.default --component prometheus
```

It gives the metrics at `OTEL_EXPORTER_PROMETHEUS_HOST` and
`OTEL_EXPORTER_PROMETHEUS_PORT`, by default `localhost:9464`, to whoever
reaches it: in a container set the host `0.0.0.0` and keep the port inside the
network. A web application may give them by a route, `/metrics`, with
[ingot-starlette](https://github.com/ak-ingots/ingot-starlette). Of several
workers each has its own metrics: run one in a container, and more containers.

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

### Metrics of the commands

A command of the command line sends what it has as it ends, as a server does;
nothing is declared for it. But each process counts from zero, under an id of
its own: thirty runs of a command are thirty series of one point, and
`increase` of Prometheus is 0. To add them up, every process of the application,
servers too, sends what it counted since the last time:

```sh
OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE=delta
```

and the collector, one with the processors of
[contrib](https://github.com/open-telemetry/opentelemetry-collector-contrib),
keeps the sum:

```yaml
processors:
  # one after another: of two that come at once the sum would drop one
  queue_batch: { num_consumers: 1 }
  # the processes of an application are one series: the id of each goes
  resource:
    attributes: [{ key: service.instance.id, action: delete }]
  # the sum drops a point that starts before the first it has seen, the first
  # one of a server after a command that ran meanwhile, or that ends before the
  # last one: each is of now
  transform:
    metric_statements:
      - context: datapoint
        conditions: [metric.aggregation_temporality == AGGREGATION_TEMPORALITY_DELTA]
        statements: ["set(start_time, Now())", "set(time, Now())"]
  # longer than the longest pause between two runs, 5m by default
  delta_to_cumulative: { max_stale: 24h }
exporters:
  prometheus: { endpoint: "0.0.0.0:9464", metric_expiration: 24h }
service:
  pipelines:
    metrics:
      receivers: [otlp]
      processors: [queue_batch, resource, transform, delta_to_cumulative]
      exporters: [prometheus]
```

- Both times, `max_stale` and `metric_expiration`, are longer than the longest
  pause between two runs: after it the sum starts from zero, and a command run
  more rarely is 1 each time.
- This pipeline is for processes sending deltas alone. Those that do not, the
  variable forgotten or another application, overwrite each other in it: they
  take a pipeline of their own.
- The metrics are of the application, not of each of its instances.
- The sum is kept by one collector, from zero when it starts again.
- Without the queue of one consumer, one in a hundred of the points sent at the
  same moment is lost.

### Attributes of an operation

An operation tells attributes of its own, to its span and to the point of its
duration, beside those above: it inherits `OTelOperation`, alone or before
the operation it extends, and gives them from its parameters. Their values
are of few types, a `Literal`, a `StrEnum` or a `bool`, as a series is kept
for each, or an `OTelBounded`, below; a class that declares another one, or a
key of the addon, fails when it is created. Its hook runs before the span, its time told nowhere:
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

### Metrics of a unit

A unit declares its own metrics, a counter or a histogram, by slots, `mt_`
the prefix of their names:

```python
class ShopConfigs(OTelConfigs):
    SHOP_PAYMENT_AMOUNT_BUCKETS = OTelBucketsConfig((1, 10, 100))


class PaidOTelAttrs(t.TypedDict):
    method: t.Literal["card", "cash"]


class ShopUnit(Unit):
    mt_paid = OTelCounterSlot("shop.payments", PaidOTelAttrs, unit="{payment}")
    mt_amount = OTelHistogramSlot(
        "shop.payment.amount", buckets=ShopConfigs.SHOP_PAYMENT_AMOUNT_BUCKETS
    )


# in the subscriber of the event of a payment, an operation of the unit
self.parent.mt_paid.add(1, {"method": "card"})
self.parent.mt_amount.record(parameters.amount)
```

- mypy checks the attributes of a dict written in the call: one kept in a
  variable of a wider typed dict passes, its other keys told too. The types of
  the values are held to few, as those of an operation, when the class is
  created.
- `OTelBounded[str]`, or of `int`, is your promise that the values are few where
  a `Literal` cannot tell them, `"http.route": OTelBounded[str]`: the template
  of a route, `/orders/{uid}`, never the path of a request, or a client makes
  series at will. Nothing checks it.
- `error.type` of the conventions is yours to tell here; that of an operation
  is told by the addon.
- The name is that of the metric, wherever the unit is placed: the values of
  two units of one class are added up.
- `buckets` are the bounds, `(1, 10, 100)`, or the config of them, as above:
  the configs of the application join `ShopConfigs` then, else the metric is a
  `TypeError`. An application declares the config again in its own configs, a
  deployment sets it: `APP_SHOP_PAYMENT_AMOUNT_BUCKETS=10,100`.
- A project without the unit of the addon, `otel`, gives a `TypeError` at the
  first access to a metric. Before the project is configured nothing is told.
- Count a change in a subscriber of its event, not in its transaction, which
  may be rolled back.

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
