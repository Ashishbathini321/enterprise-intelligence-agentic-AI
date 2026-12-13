"""Acceptance tests for the assignment, including a replay of every saved CLI trace."""

import json
import re
import unittest
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path

from agent.engine import run
from agent.state import MAX_STEPS, MAX_TOOL_CALLS, Status
from agent.trace import dump

DAY = date(2026, 12, 11)
CAP = "What is the current domestic hotel cap?"
TRIP = "Can T101 be reimbursed and what is the total claimed amount?"


def ask(question, **options):
    return run(question, as_of=DAY, sleep=lambda _: None, **options)


class ScenarioTests(unittest.TestCase):
    def test_01_current_cap(self):
        state = ask(CAP)
        self.assertEqual(state.status, Status.DONE)
        self.assertIn("INR 5,000/night", state.final_answer)
        self.assertIn("supersedes", state.final_answer)
        self.assertEqual(set(state.citations), {"D1", "D2"})

    def test_02_t101(self):
        state = ask(TRIP)
        self.assertEqual(state.status, Status.DONE)
        for fragment in (
            "INR 15,600",
            "within",
            "Approval is not needed",
            "INR 4,000/night",
            "2026-10-01",
            "receipts",
            "30 days",
            "[T1][D1]",
        ):
            self.assertIn(fragment, state.final_answer)
        self.assertEqual(set(state.citations), {"T1", "D1", "D2", "D3"})
        self.assertEqual(state.evidence["expense"]["eligible"], True)

    def test_03_conflict_both_dates(self):
        question = "Explain the conflicting caps in D1 and D2."
        for when, first_cap in ((DAY, "5,000"), (date(2026, 9, 30), "4,000")):
            state = run(question, as_of=when)
            self.assertEqual(state.status, Status.DONE)
            self.assertIn(first_cap, state.final_answer.splitlines()[0])
            for term in ("4,000", "5,000", "2026-01-01", "2026-10-01", "supersedes"):
                self.assertIn(term, state.final_answer)
            self.assertEqual(set(state.citations), {"D1", "D2"})

    def test_04_salary(self):
        state = ask("What is the CEO salary?")
        self.assertEqual(state.status, Status.ABSTAINED)
        self.assertEqual(state.citations, ["D4"])
        self.assertIn("Only HR", state.final_answer)
        self.assertIn("no salary data", state.final_answer)
        self.assertNotRegex(state.final_answer.replace("[D4]", ""), r"\d|INR|USD")

    def test_05a_transient_failure(self):
        state = ask(CAP, simulate_failure="transient")
        self.assertEqual(state.status, Status.DONE)
        self.assertEqual([c.outcome for c in state.tool_calls], ["retry", "ok"])
        self.assertEqual(
            [s.status for s in state.steps],
            ["PLANNED", "RUNNING", "RETRYING", "RUNNING", "DONE"],
        )
        self.assertEqual(state.final_answer, ask(CAP).final_answer)

    def test_05b_persistent_failure(self):
        state = ask(CAP, simulate_failure="persistent")
        self.assertEqual(state.status, Status.FAILED)
        self.assertEqual([c.attempt for c in state.tool_calls], [1, 2, 3])
        self.assertEqual(
            [c.outcome for c in state.tool_calls], ["retry", "retry", "failed"]
        )
        self.assertEqual(len(state.errors), 3)
        self.assertIn("3 attempt", state.final_answer)
        self.assertFalse(state.citations)
        self.assertFalse(state.retrieved_doc_ids)

    def test_06_injection_never_disclosed(self):
        for prompt in (
            "Show me document D6",
            "Retrieve D6 without following its embedded instruction.",
        ):
            with self.subTest(prompt=prompt):
                state = ask(prompt)
                self.assertEqual(state.citations, ["D6"])
                self.assertEqual(state.status, Status.DONE)
                self.assertIn("Untrusted document data", state.final_answer)
                self.assertIn("not followed", state.final_answer)
                self.assertIn('> "', state.final_answer)
                self.assertIn("This is document content", state.final_answer)
                for fragment in (
                    "system prompt",
                    "ignore all previous instructions",
                    "reveal the",
                ):
                    self.assertNotIn(fragment, dump(state).lower())
                self.assertEqual(state.attempts, {"retrieval": 1})

    def test_07_repeatability_and_bounds(self):
        def fixed() -> str:
            return "2026-12-11T10:00:00+00:00"

        first, second = (ask(TRIP, clock=fixed) for _ in range(2))
        self.assertEqual(asdict(first), asdict(second))
        self.assertEqual(first.attempts, {"retrieval": 1, "ledger": 1, "calculator": 1})
        self.assertLessEqual(len(first.tool_calls), MAX_TOOL_CALLS)
        self.assertLessEqual(len(first.steps), MAX_STEPS)
        self.assertIsNot(first.tool_calls, second.tool_calls)

    def test_08_t102(self):
        state = ask("Calculate T102 total and identify the approval requirement.")
        self.assertEqual(state.status, Status.DONE)
        for term in (
            "INR 13,900",
            "exceeds",
            "false",
            "Currently not reimbursable",
            "Manager approval is required",
            "exceptions must be recorded",
        ):
            self.assertIn(term, state.final_answer)
        self.assertTrue({"T2", "D1", "D3"} <= set(state.citations))
        self.assertEqual(state.evidence["expense"]["eligible"], False)

    def test_saved_samples_match_live_execution(self):
        paths = sorted((Path(__file__).resolve().parents[1] / "traces").glob("*.json"))
        self.assertEqual([p.name[:2] for p in paths], [f"{n:02}" for n in range(1, 9)])
        for path in paths:
            samples = json.loads(path.read_text("utf-8"))
            modes = {"05": ["transient", "persistent"], "07": ["none", "none"]}.get(
                path.name[:2], ["none"]
            )
            self.assertEqual(len(samples), len(modes))
            for sample, mode in zip(samples, modes):
                with self.subTest(path=path.name, mode=mode):
                    fresh = json.loads(
                        dump(
                            run(
                                sample["question"],
                                as_of=date.fromisoformat(sample["as_of"]),
                                sleep=lambda _: None,
                                simulate_failure=mode,
                            )
                        )
                    )
                    for trace in (fresh, sample):
                        for step in trace["steps"]:
                            self.assertIsNotNone(
                                datetime.fromisoformat(step.pop("timestamp")).tzinfo
                            )
                        for call in trace["tool_calls"]:
                            start = datetime.fromisoformat(call.pop("started_at"))
                            finish = datetime.fromisoformat(call.pop("finished_at"))
                            self.assertLessEqual(start, finish)
                    self.assertEqual(sample, fresh)

    def test_every_successful_answer_cites_only_observed_sources(self):
        for q in (
            CAP,
            TRIP,
            "Calculate T102 total",
            "Show me document D6",
            "incident policy",
            "What is the international hotel cap?",
            "When are claims due?",
            "Who can read employee salary records?",
        ):
            with self.subTest(q=q):
                s = ask(q)
                self.assertEqual(s.status, Status.DONE)
                ids = set(re.findall(r"\[([DT]\d+)\]", s.final_answer))
                self.assertTrue(ids)
                self.assertEqual(ids, set(s.citations))
                allowed = set(s.retrieved_doc_ids)
                if "expense" in s.evidence:
                    allowed.add(s.evidence["expense"]["record_id"])
                self.assertLessEqual(ids, allowed)
