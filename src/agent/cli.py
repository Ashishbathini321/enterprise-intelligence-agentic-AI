"""Command-line entry point. In trace mode stdout is exactly one JSON object."""

import argparse
from collections.abc import Sequence
from datetime import date

from .engine import run
from .state import Status
from .trace import dump


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline enterprise policy and expense agent"
    )
    parser.add_argument("question", help="One policy or single-trip question")
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        metavar="YYYY-MM-DD",
        help="Policy date (default: today's local date)",
    )
    parser.add_argument(
        "--trace", action="store_true", help="Emit full JSON state including the answer"
    )
    parser.add_argument(
        "--simulate-failure",
        choices=("none", "transient", "persistent"),
        default="none",
    )
    args = parser.parse_args(argv)
    state = run(args.question, as_of=args.as_of, simulate_failure=args.simulate_failure)
    print(dump(state) if args.trace else state.final_answer)
    return 1 if state.status == Status.FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
