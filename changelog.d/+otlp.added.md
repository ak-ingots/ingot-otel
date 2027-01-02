Added `OTelOtlpGrpcUnit` and `OTelOtlpHttpUnit`, of
`ingot_otel.contrib.otlp.grpc` and `.http`: units that send the metrics and the
spans by OTLP, with no hook to write. The README tells how to add up the metrics
of the commands.
