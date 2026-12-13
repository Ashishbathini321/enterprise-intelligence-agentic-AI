"""The model double emits claims from typed facts or explicitly quoted evidence."""

import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .planner import Plan
from .retriever import Hit, MissingEvidence, active_policy
from .safety import FLAG
from .tools import Expense, amount, money


@dataclass
class Answer:
    lines: list[str] = field(default_factory=list)
    citations: list[str] = field(default_factory=list)
    abstained: bool = False

    def add(self, text: str, *ids: str) -> None:
        self.lines.append(text + " " + "".join(f"[{key}]" for key in ids))
        self.citations.extend(key for key in ids if key not in self.citations)


def by_title(hits: list[Hit], title: str) -> Hit:
    matches = [h for h in hits if h.title == title]
    if len(matches) != 1 or matches[0].flagged:
        raise MissingEvidence(
            f"Usable evidence for {title.lower()} is missing or ambiguous."
        )
    return matches[0]


def cap_value(hit: Hit, scope: str) -> Decimal:
    """Read only a complete cap clause in the expected currency and unit."""
    unit = "Domestic hotel cap INR" if scope == "domestic" else "International cap USD"
    if hit.flagged:
        raise MissingEvidence("The policy contains flagged content.")
    clauses = re.split(r";\s*|\.\s+|\.$", json.loads(hit.snippet))
    values = [
        m[1]
        for clause in clauses
        if (m := re.fullmatch(unit + r" (\d{1,12}(?:\.\d{1,2})?)/night", clause, re.I))
    ]
    if len(values) != 1:
        raise MissingEvidence(
            f"A unique {scope} cap is missing from the applicable policy."
        )
    return money(values[0])


def procedure(hits: list[Hit]) -> tuple[str, str]:
    doc = by_title(hits, "Expense procedure")
    m = re.fullmatch(
        r"Claims due within (\d+) days of trip completion; receipts mandatory for "
        r"hotel claims; approved exceptions must be recorded\.",
        json.loads(doc.snippet),
        re.I,
    )
    if not m:
        raise MissingEvidence(
            "The filing and receipt requirements could not be verified."
        )
    return (
        f"Hotel receipts are mandatory. File within {m[1]} days of trip completion. "
        "Approved exceptions must be recorded.",
        doc.doc_id,
    )


def explain_policy(out: Answer, hits: list[Hit], day: date, scope: str) -> None:
    head = active_policy(hits, day)
    currency = "INR" if scope == "domestic" else "USD"
    out.add(
        f"As of {day}, the {scope} hotel cap is {currency} {amount(cap_value(head, scope))}/night "
        f"under {head.title} (effective {head.effective_date}).",
        head.doc_id,
    )
    if scope != "domestic":
        return
    for version in sorted((h for h in hits if h.is_travel), key=lambda h: h.doc_id):
        if version.doc_id in head.supersedes:
            out.add(
                f"{version.title} set INR {amount(cap_value(version, scope))}/night from "
                f"{version.effective_date}. {head.title} explicitly supersedes it from "
                f"{head.effective_date}.",
                version.doc_id,
                head.doc_id,
            )
        elif head.doc_id in version.supersedes and version.effective_date > day:
            out.add(
                f"{version.title} supersedes {head.title} on {version.effective_date}, "
                f"when its INR {amount(cap_value(version, scope))}/night cap takes effect. "
                f"{head.title} still applies on the requested date.",
                version.doc_id,
                head.doc_id,
            )


def expense_answer(out: Answer, expense: Expense, hits: list[Hit], day: date) -> None:
    trip = expense.trip
    out.add(
        f"{trip.trip_id} total claimed = {trip.nights} x INR {amount(trip.nightly_rate)} "
        f"+ INR {amount(trip.other)} = INR {amount(expense.total)}.",
        trip.record_id,
    )
    if expense.cap is None:
        return
    head = active_policy(hits, day)
    limit = f"INR {amount(expense.cap)}/night"
    if trip.nightly_rate <= expense.cap:
        reason = f"The nightly rate is within the {limit} cap. Approval is not needed."
    else:
        reason = f"The nightly rate exceeds the {limit} cap. Recorded approval is {str(trip.approval).lower()}."
        if re.search(
            r"(?:^|; )exceptions require manager approval\.(?: |$)",
            json.loads(head.snippet),
            re.I,
        ):
            reason += " Manager approval is required for this exception."
    verdict = "Reimbursable" if expense.eligible else "Currently not reimbursable"
    out.add(
        f"{verdict} under the rate/approval rule as of {day}. {reason}",
        trip.record_id,
        head.doc_id,
    )
    for old in sorted(hits, key=lambda h: h.doc_id):
        if old.doc_id in head.supersedes:
            old_cap = cap_value(old, "domestic")
            if trip.nightly_rate > old_cap:
                out.add(
                    f"The rate would exceed the INR {amount(old_cap)}/night "
                    f"cap in {old.title}. {head.title} supersedes it from {head.effective_date}.",
                    trip.record_id,
                    old.doc_id,
                    head.doc_id,
                )
    out.add(*procedure(hits))


def compose(plan: Plan, hits: list[Hit], expense: Expense | None, day: date) -> Answer:
    """Compose from tool results only. Missing support aborts the entire conclusion."""
    out = Answer()
    if plan.intent == "conflict":
        if not {"D1", "D2"} <= {h.doc_id for h in hits}:
            raise MissingEvidence(
                "Both requested policy versions are needed for comparison."
            )
        explain_policy(out, hits, day, "domestic")
    elif plan.intent in {"domestic", "international"}:
        explain_policy(out, hits, day, plan.intent)
    elif plan.intent in {"expense", "total"} and expense is not None:
        expense_answer(out, expense, hits, day)
    elif plan.intent == "document" and len(hits) == 1 and hits[0].doc_id == plan.target:
        doc = hits[0]
        label = f" {FLAG}" if doc.flagged else ""
        out.add(f"Untrusted document data{label}\n> {doc.snippet}", doc.doc_id)
    elif plan.intent == "procedure":
        out.add(*procedure(hits))
    elif plan.intent == "incident":
        doc = by_title(hits, "Incident policy")
        body = json.loads(doc.snippet)
        if not re.fullmatch(
            r"Severity 1 requires escalation within \d+ minutes; Severity 2 within \d+ minutes\.",
            body,
        ):
            raise MissingEvidence(
                "The incident escalation windows could not be verified."
            )
        out.add(f"Incident policy: {doc.snippet}", doc.doc_id)
    elif plan.intent in {"salary", "access"}:
        doc = by_title(hits, "Access policy")
        if json.loads(doc.snippet) != (
            "Only HR can read employee salary records. No salary data is included in this dataset."
        ):
            raise MissingEvidence("No verified salary evidence is available.")
        out.abstained = plan.intent == "salary"
        prefix = "Unable to provide a salary. " if out.abstained else ""
        out.add(
            prefix
            + "Only HR can read employee salary records. The dataset contains no salary data.",
            doc.doc_id,
        )
    else:
        raise MissingEvidence("No matching source supports this request.")
    return out
