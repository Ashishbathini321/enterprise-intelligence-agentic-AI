"""Bounded, observable retry policy for synchronous read-only tools."""

import time
from collections.abc import Callable
from typing import TypeVar

from .state import MAX_TOOL_CALLS, ExecutionState, Status
from .trace import ToolCall, utc_now

T = TypeVar("T")
MAX_ATTEMPTS = 3


class ToolFailure(Exception):
    """Safe, user-facing tool failure; never includes raw file or exception text."""


def invoke(
    state: ExecutionState,
    name: str,
    operation: Callable[[], T],
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], str] = utc_now,
) -> T:
    """Retry I/O errors twice. Invalid records fail immediately and are auditable."""
    if name in state.attempts or state.status != Status.RUNNING:
        raise RuntimeError("Tool must run once per plan, in the running state")
    for attempt in range(1, MAX_ATTEMPTS + 1):
        if len(state.tool_calls) >= MAX_TOOL_CALLS:
            raise ToolFailure("The tool-call budget was exhausted.")
        state.attempts[name] = attempt
        start = clock()
        delay = 0.0
        try:
            result = operation()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            retryable = isinstance(exc, OSError)
            category = "I/O error" if retryable else "invalid local data"
            message = f"{name} attempt {attempt}: {category}"
            state.errors.append(message)
            if retryable and attempt < MAX_ATTEMPTS:
                delay = 0.05 * 2 ** (attempt - 1)
            outcome = "retry" if delay else "failed"
        else:
            state.tool_calls.append(
                ToolCall(len(state.steps), name, attempt, "ok", start, clock())
            )
            return result
        state.tool_calls.append(
            ToolCall(len(state.steps), name, attempt, outcome, start, clock(), delay)
        )
        if not delay:
            raise ToolFailure(f"{name} failed after {attempt} attempt(s): {category}.")
        state.transition(Status.RETRYING, clock)
        sleep(delay)
        state.transition(Status.RUNNING, clock)
    raise AssertionError("Unreachable retry branch")
