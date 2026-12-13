"""Exact INR arithmetic and a read-only, validated ledger lookup."""

import json
import re
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from pathlib import Path


def money(value: object) -> Decimal:
    """Accept nonnegative INR up to 12 whole digits with optional paise."""
    if type(value) not in (int, str, Decimal) or not re.fullmatch(
        r"\d{1,12}(?:\.\d{1,2})?", str(value), re.ASCII
    ):
        raise ValueError("Invalid INR amount")
    return Decimal(str(value))


@dataclass(frozen=True)
class Trip:
    record_id: str
    trip_id: str
    nights: int
    nightly_rate: Decimal
    other: Decimal
    approval: bool

    def __post_init__(self) -> None:
        if not re.fullmatch(r"T\d+", self.record_id) or not re.fullmatch(
            r"T\d+", self.trip_id
        ):
            raise ValueError("Invalid ledger identifier")
        if type(self.nights) is not int or not 1 <= self.nights <= 999_999:
            raise ValueError("Invalid number of nights")
        if type(self.approval) is not bool:
            raise ValueError("Invalid approval flag")
        object.__setattr__(self, "nightly_rate", money(self.nightly_rate))
        object.__setattr__(self, "other", money(self.other))


def lookup(path: Path, trip_id: str) -> Trip | None:
    """Return a unique trip. Duplicate identifiers make the ledger ambiguous."""
    rows = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    if not isinstance(rows, list):
        raise ValueError("Expected a ledger array")
    by_trip: dict[str, Trip] = {}
    record_ids: set[str] = set()
    for row in rows:
        trip = Trip(
            row["record_id"],
            row["trip_id"],
            row["nights"],
            row["nightly_rate_INR"],
            row["other_expenses_INR"],
            row["approval"],
        )
        if trip.record_id in record_ids or trip.trip_id in by_trip:
            raise ValueError("Duplicate ledger identifier")
        by_trip[trip.trip_id] = trip
        record_ids.add(trip.record_id)
    return by_trip.get(trip_id)


@dataclass(frozen=True)
class Expense:
    trip: Trip
    total: Decimal
    cap: Decimal | None
    eligible: bool | None


def calculate(trip: Trip, cap: Decimal | None = None) -> Expense:
    """Apply the inclusive cap or recorded approval. Never round ledger values."""
    if cap is not None:
        cap = money(cap)
    with localcontext(Context(prec=32)):
        total = trip.nights * trip.nightly_rate + trip.other
    eligible = None if cap is None else trip.nightly_rate <= cap or trip.approval
    return Expense(trip, total, cap, eligible)


def amount(value: Decimal) -> str:
    """Group whole units and show exactly two places when paise are present."""
    whole, _, fraction = format(value, ",f").partition(".")
    return f"{whole}.{fraction.ljust(2, '0')}" if fraction.strip("0") else whole
