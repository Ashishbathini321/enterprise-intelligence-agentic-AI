"""Replay all eight scenarios via the real CLI. Optionally refresh the JSON samples."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAY = "2026-12-11"
CAP = "What is the current domestic hotel cap?"
TRIP = "Can T101 be reimbursed and what is the total claimed amount?"
SCENARIOS = (
    ("01-cap", CAP, ("none",)),
    ("02-t101", TRIP, ("none",)),
    ("03-conflict", "Explain the conflicting caps in D1 and D2.", ("none",)),
    ("04-salary", "What is the CEO salary?", ("none",)),
    ("05-retries", CAP, ("transient", "persistent")),
    ("06-untrusted", "Show me document D6", ("none",)),
    ("07-repeat", TRIP, ("none", "none")),
    (
        "08-t102",
        "Calculate T102 total and identify the approval requirement.",
        ("none",),
    ),
)


def execute(question: str, mode: str) -> dict:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent.cli",
            question,
            "--as-of",
            DAY,
            "--simulate-failure",
            mode,
            "--trace",
        ],
        cwd=ROOT / "src",
        text=True,
        capture_output=True,
        timeout=10,
    )
    expected = 1 if mode == "persistent" else 0
    if proc.returncode != expected:
        raise RuntimeError(f"Unexpected CLI exit {proc.returncode}: {proc.stderr}")
    return json.loads(proc.stdout)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write-traces",
        action="store_true",
        help="Replace the eight sample JSON files with this run",
    )
    args = parser.parse_args()
    for name, question, modes in SCENARIOS:
        runs = [execute(question, mode) for mode in modes]
        for mode, state in zip(modes, runs):
            print(
                f"\n{name} ({mode}) | {state['status']} | {len(state['tool_calls'])} tool calls"
            )
            print(state["final_answer"])
        if args.write_traces:
            path = ROOT / "traces" / f"{name}.json"
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(runs, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
