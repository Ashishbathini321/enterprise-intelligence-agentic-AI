"""Execute an acyclic plan. Tools read local files and never accept document commands."""

import time
from collections.abc import Callable
from datetime import date
from functools import partial
from pathlib import Path

from .answerer import cap_value, compose
from .planner import Plan, plan
from .retriever import Hit, MissingEvidence, active_policy, search
from .retry import ToolFailure, invoke
from .state import ExecutionState, Status
from .tools import calculate, lookup
from .trace import utc_now

DATA = Path(__file__).with_name("data")


def retrieve(path: Path, task: Plan, day: date) -> list[Hit]:
    """Expand the recognized intent to search terms, without using document text as control."""
    query = {
        "expense": "travel policy domestic hotel cap expense procedure receipts",
        "domestic": "travel policy domestic hotel cap",
        "conflict": "travel policy domestic hotel cap D1 D2",
        "international": "travel policy international cap",
        "salary": "salary access policy",
        "access": "salary access policy",
        "procedure": "expense procedure receipt claims",
        "incident": "incident severity escalation",
        "document": task.target,
    }[task.intent]
    hits = search(
        path, query, day, doc_id=task.target if task.intent == "document" else ""
    )
    if task.intent == "document":
        return hits
    titles = {
        "expense": ("Expense procedure",),
        "procedure": ("Expense procedure",),
        "incident": ("Incident policy",),
        "access": ("Access policy",),
        "salary": ("Access policy",),
    }.get(task.intent, ())
    return [
        h
        for h in hits
        if (h.title in titles and (h.effective_date is None or h.effective_date <= day))
        or (
            task.intent in {"expense", "conflict", "domestic", "international"}
            and h.is_travel
        )
    ]


def run(
    question: str,
    *,
    as_of: date | None = None,
    data_dir: Path = DATA,
    simulate_failure: str = "none",
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], str] = utc_now,
) -> ExecutionState:
    """Answer one independent request and retain its complete public execution state."""
    if simulate_failure not in {"none", "transient", "persistent"}:
        raise ValueError("Unknown simulation mode")
    day = as_of or date.today()
    task = plan(question)
    state = ExecutionState.start(question, day, task, clock)
    state.transition(Status.RUNNING, clock)
    state.failure_mode = simulate_failure
    call = partial(invoke, state, clock=clock, sleep=sleep)
    hits: list[Hit] = []
    expense = None

    def fetch() -> list[Hit]:
        if simulate_failure == "persistent" or (
            simulate_failure == "transient" and state.attempts["retrieval"] == 1
        ):
            raise OSError("Simulated retrieval failure")
        return retrieve(data_dir / "documents.jsonl", task, day)

    try:
        if task.route == "abstain":
            if task.intent == "scope":
                raise MissingEvidence(
                    "Specify domestic or international travel to select a cap."
                )
            raise MissingEvidence(
                "No supported record and operation match this question."
            )
        if task.route in {"retrieval", "both"}:
            hits = call("retrieval", fetch)
            state.retrieved_doc_ids = [h.doc_id for h in hits]
            state.evidence["documents"] = [
                {"doc_id": h.doc_id, "score": h.score, "flagged": h.flagged}
                for h in hits
            ]
        if task.route in {"calculator", "both"}:
            trip = call("ledger", lambda: lookup(data_dir / "ledger.json", task.target))
            if trip is None:
                raise MissingEvidence(f"The ledger has no record for {task.target}.")
            limit = None
            if task.route == "both":
                head = active_policy(hits, day)
                limit = cap_value(head, "domestic")
                state.evidence["active_policy"] = head.doc_id
            expense = call("calculator", lambda: calculate(trip, limit))
            state.evidence["expense"] = {
                "record_id": trip.record_id,
                "nights": trip.nights,
                "nightly_rate_INR": str(trip.nightly_rate),
                "other_expenses_INR": str(trip.other),
                "approval": trip.approval,
                "total_INR": str(expense.total),
                "cap_INR": None if limit is None else str(limit),
                "eligible": expense.eligible,
            }
        answer = compose(task, hits, expense, day)
        state.final_answer = "\n".join(answer.lines)
        state.citations = answer.citations
        target = Status.ABSTAINED if answer.abstained else Status.DONE
    except MissingEvidence as exc:
        state.final_answer = f"Unable to answer. {exc}"
        target = Status.ABSTAINED
    except ToolFailure as exc:
        state.final_answer = f"Unable to verify the answer. {exc}"
        target = Status.FAILED
    state.transition(target, clock)
    return state
