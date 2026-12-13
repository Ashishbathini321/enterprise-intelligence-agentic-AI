"""BM25 retrieval over local records, with a distinct policy authority check."""

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .safety import inspect_text


@dataclass(frozen=True)
class Hit:
    doc_id: str
    title: str
    effective_date: date | None
    supersedes: tuple[str, ...]
    score: float
    snippet: str
    flagged: bool

    @property
    def is_travel(self) -> bool:
        return re.fullmatch(r"Travel policy v\d+", self.title) is not None


class MissingEvidence(Exception):
    """The available evidence is insufficient for a supported conclusion."""


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def search(path: Path, query: str, as_of: date, *, doc_id: str = "") -> list[Hit]:
    """Rank matches. Retain all matched versions, including future comparison data."""
    rows = [
        json.loads(line)
        for line in path.read_text("utf-8").splitlines()
        if line.strip()
    ]
    counts: list[Counter[str]] = []
    seen: set[str] = set()
    for row in rows:
        key = row["doc_id"]
        if not re.fullmatch(r"D\d+", key) or key in seen:
            raise ValueError("Invalid document identifier")
        seen.add(key)
        counts.append(Counter(tokens(f"{key} {row['title']} {row['text']}")))
    average = sum(c.total() for c in counts) / len(rows) if rows else 1
    terms = sorted(set(tokens(query)))
    document_frequency = Counter(word for words in counts for word in words)
    idf = {}
    for word in terms:
        df = document_frequency[word]
        idf[word] = math.log1p((len(rows) - df + 0.5) / (df + 0.5))
    hits = []
    for row, words in zip(rows, counts):
        key = row["doc_id"]
        length_factor = 1.2 * (0.25 + 0.75 * words.total() / average)
        score = sum(
            idf[w] * words[w] * 2.2 / (words[w] + length_factor)
            for w in terms
            if w in words
        )
        if (doc_id and key != doc_id) or (not doc_id and not score):
            continue
        effective = row["effective_date"]
        when = None if effective is None else date.fromisoformat(effective)
        refs = row["supersedes"]
        if not isinstance(refs, list) or any(
            not isinstance(ref, str) or not re.fullmatch(r"D\d+", ref) for ref in refs
        ):
            raise ValueError("Invalid supersession metadata")
        safe = inspect_text(row["text"])
        hits.append(
            Hit(
                key,
                row["title"],
                when,
                tuple(refs),
                round(score, 8),
                safe.snippet,
                safe.flagged,
            )
        )
    return sorted(
        hits,
        key=lambda h: (
            h.effective_date is not None and h.effective_date > as_of,
            -h.score,
            h.doc_id,
        ),
    )


def active_policy(hits: list[Hit], as_of: date) -> Hit:
    """Require a single effective head with chronologically valid supersession."""
    versions = {h.doc_id: h for h in hits if h.is_travel}
    if any(h.effective_date is None for h in versions.values()):
        raise MissingEvidence("A travel policy has no effective date.")
    eligible = {
        k: h
        for k, h in versions.items()
        if h.effective_date and h.effective_date <= as_of
    }
    if not eligible:
        raise MissingEvidence(f"No travel policy is effective on {as_of}.")
    retired: set[str] = set()
    for h in eligible.values():
        for ref in h.supersedes:
            older = eligible.get(ref)
            if older is None or older.effective_date >= h.effective_date:
                raise MissingEvidence(
                    "The policy version history is incomplete or inconsistent."
                )
            retired.add(ref)
    heads = set(eligible) - retired
    if len(heads) != 1:
        raise MissingEvidence(
            "Multiple effective policies have no clear supersession order."
        )
    head = eligible[heads.pop()]
    if head.flagged:
        raise MissingEvidence("The applicable policy contains flagged content.")
    return head
