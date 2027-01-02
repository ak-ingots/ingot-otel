# Ingot Otel Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## [0.3.0] - 2027-01-02
### Added
- Added `OTelOtlpGrpcUnit` and `OTelOtlpHttpUnit`, of
  `ingot_otel.contrib.otlp.grpc` and `.http`: units that send the metrics and the
  spans by OTLP, with no hook to write. The README tells how to add up the metrics
  of the commands.
- Added `OTelPrometheusExporter` and `OTelPrometheusServer`, of
  `ingot_otel.contrib.prometheus` and the extra `prometheus`: the metrics of a
  server given to Prometheus on a port of their own.
- Added the slots `metrics_exporter` and `traces_exporter` of `OTelUnit`: where
  the metrics go is changed without the traces.

## [0.2.0] - 2026-12-31
### Added
- Added `OTelCounterSlot` and `OTelHistogramSlot`: a unit declares its own
  metrics, their attributes checked by mypy, and `OTelBucketsConfig`, the buckets
  of a histogram as a config. `OTelBounded` takes a string or a number as an
  attribute, its values promised to be few.

## [0.1.0] - 2026-12-31
### Added
- Added `OTelOperation`: an operation tells attributes of its own, of values
  of few types, to its span and to the point of its duration.
- Added `OTelProject`: the operations measured and traced by OpenTelemetry, the
  `trace_id` in the log records of their runs.
