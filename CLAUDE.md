# CLAUDE.md

Guidance for Claude Code in this repository. Keep it under 200 lines and do not
repeat what README or the ADRs say: link to them.

## What this is

`ingot-otel`: an addon of [Ingots](https://github.com/ak-ingots/ingots) for
OpenTelemetry. The SDK is given as it is; the addon measures the operations
and owns the providers.
A library (ADR 0003), Python >= 3.14, part of the
[ak-ingots](https://github.com/ak-ingots) ecosystem; the meta repository
`ingots-libs` holds the ecosystem-wide decisions in `docs/adr/`.

## Layout

- `project.py`: `OTelProject`, with `OTelSettingsUnit` (`settings.py`, the
  configs `OTEL_*`, and `OTelBucketsConfig`, the buckets of a histogram) and
  `OTelLoggingUnit` (`logging.py`, the logger `ingot_otel`).
- `operations/`: the unit of the operations with the runner of the addon,
  `runner.py`; `operation.py`, `OTelOperation`, the operation telling
  attributes of its own.
- `metrics.py`: the slots of the metrics of a unit, `mt_*`, and the instruments
  they give.
- `attrs.py`: the check of the types of the attributes of a metric and
  `OTelBounded`, the promise that the values of one are few, shared by
  the operations and the metrics.
- `otel/`: the unit of OpenTelemetry, the providers of the project;
  `exporters.py`, where the metrics and the traces go, a strategy each.
- `contrib/`, each module under an extra of its own, never imported by the rest
  of the package: `otlp/`, the exporters and the units sending by OTLP,
  `grpc.py` and `http.py`; `prometheus.py`, the exporter keeping the metrics
  for Prometheus and the server giving them.

## Commands

Everything goes through `make` (run `make` alone for the target list); uv
provides the environments and interpreters.

```bash
make check        # what CI runs: lint, test, coverage, wheel-test, cl-check
make lint         # black --check, isort --check, flake8, mypy --strict
make test         # unittest on the working tree
make coverage     # the same under coverage; fails below 99%
make wheel-test   # unittest on the built wheel, PYTHONS="3.14 3.15"
make format       # isort, black
```

One test: `uv run python -m unittest tests.test_canary.CanaryTestCase`.

## Rules

The rules of every package, the commits, GitHub, the releases, the code
and the comments, are in the `CLAUDE.md` of the meta repository
(`ingots-libs`, next to this one) and in its `docs/adr/`. Of this package:

- The supported interpreters are listed in three places with nothing linking
  them: `PYTHONS` in the Makefile, the classifiers and the `wheel` matrix in
  `.github/workflows/ci.yml`. Change them together.
- A class takes the prefix `OTel`, so that an application imports it under
  its own name.

## Design

`docs/design/otel/` of the meta repository.
