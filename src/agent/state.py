"""Request-local state with checked transitions and an explicit execution budget."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from .planner import Plan
from .trace import Step, ToolCall

MAX_TOOL_CALLS = 9
MAX_STEPS = 16  # planned + running + 6 retry/resume pairs + terminal = 15


class Status(str, Enum):
    PLANNED = "PLANNED"
    RUNNING = "RUNNING"
    RETRYING = "RETRYING"
    DONE = "DONE"
    ABSTAINED = "ABSTAINED"
    FAILED = "FAILED"


@dataclass
class ExecutionState:
    request_id: str
    question: str
    as_of: str
    plan: Plan
    status: Status = Status.PLANNED
    failure_mode: str = "none"
    steps: list[Step] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    attempts: dict[str, int] = field(default_factory=dict)
    retrieved_doc_ids: list[str] = field(default_factory=list)
    evidence: dict[str, object] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    final_answer: str = ""
    citations: list[str] = field(default_factory=list)

    @classmethod
    def start(
        cls, question: str, day: date, plan: Plan, clock: Callable[[], str]
    ) -> "ExecutionState":
        key = json.dumps([question, day.isoformat()], ensure_ascii=True).encode()
        state = cls(
            hashlib.sha256(key).hexdigest()[:20], question, day.isoformat(), plan
        )
        state.steps.append(Step(1, state.status.value, clock()))
        return state

    def transition(self, target: Status, clock: Callable[[], str]) -> None:
        allowed = {
            Status.PLANNED: {Status.RUNNING},
            Status.RUNNING: {
                Status.RETRYING,
                Status.DONE,
                Status.ABSTAINED,
                Status.FAILED,
            },
            Status.RETRYING: {Status.RUNNING, Status.FAILED},
        }
        if target not in allowed.get(self.status, ()) or len(self.steps) >= MAX_STEPS:
            raise RuntimeError("Invalid execution transition or exhausted budget")
        self.status = target
        self.steps.append(Step(len(self.steps) + 1, target.value, clock()))
