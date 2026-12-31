"""The runner measuring the operations."""

__all__ = ("TRACE_ID", "OTelOperationsRunner")

import asyncio
import contextlib
import logging
import time
import typing as t
import weakref
from collections.abc import Callable, Iterator, Mapping

from ingots.defaults.logging.context import LogContextVar
from ingots.defaults.operations import (
    BaseOperation,
    OperationMetadata,
    OperationPermissionsError,
    OperationsRunner,
)
from opentelemetry import trace
from opentelemetry.semconv.attributes.error_attributes import ERROR_TYPE

from ..constants import (
    OPERATION_CLASS,
    OPERATION_NAME,
    OPERATION_OUTCOME,
    RUN_UID,
    OTelOutcome,
)
from .operation import OTelOperation

if t.TYPE_CHECKING:
    from ..project import OTelProject

logger = logging.getLogger(__name__)

TRACE_ID: t.Final = LogContextVar[str]("trace_id")
"""The id of the trace of the span of the run, in the log records of it."""


class OTelOperationsRunner(OperationsRunner):
    """
    Runs the operations as the runner of the defaults, telling each run: a
    span and a point of the histogram of durations, the id of the trace in
    its log records. Before the project configures the unit of OpenTelemetry
    it tells nothing.
    """

    project: "OTelProject"

    def __init__(self) -> None:
        super().__init__()
        # A refusal is told once: the error goes on through the operations
        # that ran the refused one, allowed themselves.
        self._refusals = weakref.WeakSet[OperationPermissionsError]()

    @t.override
    async def _check(
        self, operation: BaseOperation[t.Any, t.Any], metadata: OperationMetadata
    ) -> None:
        try:
            await super()._check(operation, metadata)
        except BaseException:
            # It will not run: the failed check is all there is to observe.
            with self._observe(operation, metadata):
                raise

    @t.override
    async def _run_operation[ParametersType, ResultType](
        self,
        operation: BaseOperation[ParametersType, ResultType],
        parameters: ParametersType,
        metadata: OperationMetadata,
    ) -> ResultType:
        with self._observe(
            operation, metadata, lambda: self._get_attrs(operation, parameters)
        ):
            return await super()._run_operation(operation, parameters, metadata)

    @contextlib.contextmanager
    def _observe(
        self,
        operation: BaseOperation[t.Any, t.Any],
        metadata: OperationMetadata,
        get_attrs: Callable[[], Mapping[str, t.Any]] = dict,
    ) -> Iterator[None]:
        otel = self.project.otel
        try:
            tracer = otel.tracer
        except AttributeError:  # not configured yet
            tracer = None
        if tracer is None:  # out of the except: else an error has it as context
            yield
            return
        name = operation.full_name
        attrs: dict[str, t.Any] = {
            **get_attrs(),
            OPERATION_NAME: name,
            OPERATION_CLASS: self._get_class(operation),
        }
        started, outcome = time.perf_counter(), OTelOutcome.OK
        with tracer.start_as_current_span(
            name,
            attributes={**attrs, RUN_UID: metadata.run_uid},
            record_exception=False,  # its text may hold the data of a user
            set_status_on_exception=False,
        ) as span:
            try:
                with self._bind_trace_id(span.get_span_context()):
                    yield
            except BaseException as error:
                outcome = self._get_outcome(error)
                if outcome is OTelOutcome.FAILED:
                    span.set_status(trace.StatusCode.ERROR)
                if outcome is not OTelOutcome.CANCELLED:  # no error
                    attrs[ERROR_TYPE] = type(error).__qualname__
                raise
            finally:
                attrs[OPERATION_OUTCOME] = outcome
                span.set_attributes(attrs)
                otel.operation_duration.record(time.perf_counter() - started, attrs)

    def _get_class(self, operation: BaseOperation[t.Any, t.Any]) -> str:
        # Of the class itself: one extending it is told by its own name.
        cls = type(operation)
        return vars(cls).get("OTEL_CLASS") or cls.__qualname__

    def _get_attrs[ParametersType](
        self,
        operation: BaseOperation[ParametersType, t.Any],
        parameters: ParametersType,
    ) -> Mapping[str, t.Any]:
        if not isinstance(operation, OTelOperation):
            return {}
        try:
            return dict(operation._get_otel_attrs(parameters))
        except Exception as error:
            # No text nor traceback: they may hold the data of a user.
            logger.warning(
                "%s failed to give its attributes: %s",
                type(operation).__qualname__,
                type(error).__qualname__,
            )
            return {}

    def _bind_trace_id(
        self, context: trace.SpanContext
    ) -> contextlib.AbstractContextManager[object]:
        if not context.is_valid:  # the SDK is disabled: an id of zeros
            return contextlib.nullcontext()
        return TRACE_ID.bind(trace.format_trace_id(context.trace_id))

    def _get_outcome(self, error: BaseException) -> OTelOutcome:
        if isinstance(error, asyncio.CancelledError):
            return OTelOutcome.CANCELLED
        if isinstance(error, OperationPermissionsError) and error not in self._refusals:
            self._refusals.add(error)
            return OTelOutcome.REFUSED
        return OTelOutcome.FAILED
