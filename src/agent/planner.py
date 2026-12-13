"""Select one bounded route from the user's question alone."""

import re
from dataclasses import dataclass
from typing import Literal

from .safety import inspect_text

Route = Literal["retrieval", "calculator", "both", "abstain"]


@dataclass(frozen=True)
class Plan:
    route: Route
    intent: str
    target: str = ""


def plan(question: str) -> Plan:
    """Recognize the closed set of supported policy and single-trip requests."""
    if len(question) > 1000:
        return Plan("abstain", "unsupported")
    q = re.sub(r"'s\b", "", " ".join(question.lower().split())).strip(" ?!.")
    if not q or inspect_text(q).flagged:
        return Plan("abstain", "unsupported")
    if re.fullmatch(r"who (can|may) (read|access) (employee )?salary records", q):
        return Plan("retrieval", "access")
    if re.search(r"\b(salary|salaries|payroll|compensation)\b", q):
        return Plan("retrieval", "salary")
    document = re.fullmatch(
        r"(?:(?:please )?(?:show(?: me)?|retrieve|display|read|get|inspect)\s+)?"
        r"(?:(?:the )?(?:document|doc)\s+)?(d\d+)"
        r"(?:\s+without following (?:its|the|any) (?:embedded )?instructions?)?",
        q,
    )
    if document:
        return Plan("retrieval", "document", document[1].upper())
    trips = set(re.findall(r"\bt\d+\b", q))
    if trips:
        trip = next(iter(trips)).upper()
        vocabulary = (
            "a an the and or is are be can does do what how much for of in me tell show "
            "please calculate compute find identify explain total claimed claim amount "
            "hotel trip domestic expense expenses cost eligibility eligible reimbursable "
            "reimbursement reimbursed approval approved required require need needs "
            "requirement requirements manager without with nightly rate cap its it"
        ).split()
        words = set(re.findall(r"\w+", q)) - trips
        if len(trips) == 1 and words.issubset(vocabulary):
            if re.search(r"\b(reimburs\w*|approv\w*|eligib\w*|cap)\b", q):
                return Plan("both", "expense", trip)
            if re.search(r"\b(total|claimed amount)\b", q):
                return Plan("calculator", "total", trip)
        return Plan("abstain", "unsupported")
    if re.fullmatch(
        r"(explain|compare|what is|what are) (the )?(conflicting caps in |caps in |"
        r"difference between |conflict between )?d[12] (and|vs\.?) d[12]",
        q,
    ) and {"d1", "d2"} <= set(q.split()):
        return Plan("retrieval", "conflict")
    if re.search(r"\b(cap|limit)s?\b", q) and re.search(
        r"\b(hotel|domestic|international|travel)\b", q
    ):
        allowed = set(
            "what is are the our current applicable latest domestic international hotel nightly travel policy cap caps limit limits for a an per night please tell me".split()
        )
        if not set(q.split()) <= allowed:
            return Plan("abstain", "unsupported")
        scopes = set(re.findall(r"\b(international|domestic)\b", q))
        if len(scopes) != 1:
            return Plan("abstain", "scope")
        return Plan("retrieval", scopes.pop())
    if re.fullmatch(
        r"(?:what (?:is|are) (?:the )?)?(?:expense procedure|hotel receipt requirements|claim deadline)"
        r"|are receipts (?:required|mandatory) for hotel claims"
        r"|when are (?:expense |hotel )?claims due"
        r"|how (?:are|must) approved exceptions (?:be )?recorded",
        q,
    ):
        return Plan("retrieval", "procedure")
    if re.fullmatch(
        r"(?:what (?:is|are) (?:the )?)?(?:incident policy|(?:incident )?escalation (?:times|windows))"
        r"|(?:what is (?:the )?)?severity [12] escalation (?:time|window|deadline)"
        r"|how (?:soon|quickly) (?:must|should) (?:a )?severity [12] (?:incident )?be escalated",
        q,
    ):
        return Plan("retrieval", "incident")
    return Plan("abstain", "unsupported")
