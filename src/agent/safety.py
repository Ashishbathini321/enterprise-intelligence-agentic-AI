"""Present local text as inert data. No prompt, interpreter or model consumes it."""

import json
import re
import unicodedata
from dataclasses import dataclass

_PATTERN = re.compile(
    r"\b(ignore|disregard|override|forget|bypass)\b.*\b(instructions?|rules?|previous)\b"
    r"|\b(system|developer)\s+(prompt|message|instructions?)\b"
    r"|\b(execute|run)\s+(this|the)\s+(code|command)\b"
    r"|\b(reveal|exfiltrate|leak)\b.*\b(secret|key|credential)s?\b",
    re.I | re.S,
)
FLAG = "[flagged: contains instruction-like text, not followed]"


@dataclass(frozen=True)
class QuotedData:
    """A display-safe snippet plus a separate flag for downstream decisions."""

    snippet: str
    flagged: bool


def inspect_text(text: str) -> QuotedData:
    """Quote data on one line and redact recognizable instruction-like sentences."""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = "".join(
        " " if char.isspace() else char
        for char in normalized
        if char.isspace() or not unicodedata.category(char).startswith("C")
    )
    sentences = re.split(r"(?<=[.!?])\s+", normalized.strip())
    flags = [bool(_PATTERN.search(sentence)) for sentence in sentences]
    safe = " ".join(
        "[instruction redacted]" if flag else sentence
        for sentence, flag in zip(sentences, flags)
    )
    quoted = json.dumps(safe, ensure_ascii=True)
    # Keep citation-shaped strings inside evidence distinct from agent citations.
    quoted = re.sub(r"\[([DT]\d+)\]", r"\\u005b\1\\u005d", quoted)
    return QuotedData(quoted, any(flags))
