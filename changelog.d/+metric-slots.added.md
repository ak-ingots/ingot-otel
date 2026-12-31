Added `OTelCounterSlot` and `OTelHistogramSlot`: a unit declares its own
metrics, their attributes checked by mypy, and `OTelBucketsConfig`, the buckets
of a histogram as a config. `OTelBounded` takes a string or a number as an
attribute, its values promised to be few.
