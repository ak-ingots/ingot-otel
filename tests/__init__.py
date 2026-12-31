import os

# The SDK reads its own OTEL_* variables: the ones of a developer's shell
# (OTEL_SDK_DISABLED, a sampler, a service name) must not decide a test.
for _name in [name for name in os.environ if name.startswith("OTEL_")]:
    del os.environ[_name]
