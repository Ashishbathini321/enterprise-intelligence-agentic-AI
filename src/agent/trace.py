"""JSON serialization for the CLI and append-only, timestamped trace events."""

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .state import ExecutionState


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True)
class Step:
    step: int
    status: str
    timestamp: str


@dataclass(frozen=True)
class ToolCall:
    step: int
    tool: str
    attempt: int
    outcome: str
    started_at: str
    finished_at: str
    retry_delay_seconds: float = 0


def dump(state: "ExecutionState") -> str:
    """Serialize only the public state. Raw document bodies stay out of the trace."""
    return json.dumps(asdict(state), indent=2, ensure_ascii=True)
