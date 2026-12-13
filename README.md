# Enterprise Intelligence Agent

An offline Python CLI for a six-document policy corpus and a two-trip expense ledger. Ask whether T101 qualifies and the answer shows the ledger arithmetic, the applicable nightly cap, the policy it replaced, and the filing requirements. Each factual line ends with its source IDs.

## Run from a checkout

Python 3.10 or newer is sufficient. From the project root on Windows PowerShell:

```powershell
$env:PYTHONPATH = (Resolve-Path ./src).Path
python -m agent.cli "Can T101 be reimbursed and what is the total claimed amount?" --as-of 2026-12-11
python scripts/scenarios.py
python -m unittest discover -s tests
```

On macOS or Linux, use `export PYTHONPATH="$PWD/src"` and the same Python commands. These commands work offline with a standard Python installation. The replay script also runs directly from a checkout without setting `PYTHONPATH`.

## Install and test

The installable package includes the data. Runtime dependencies are all in the standard library. The optional test extra installs pytest. Provision development packages once from your usual index or a local wheel directory.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[test]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m agent.cli "T101 total"
```

On macOS or Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install ".[test]"
.venv/bin/python -m pytest -q
.venv/bin/python -m agent.cli "T101 total"
```

For an air-gapped installation with compatible build and test wheels already in `wheelhouse/`, add `--no-index --find-links wheelhouse` to the pip command. Alternatively, the checkout commands above run the identical test cases without installing anything. From an environment with pytest installed, the one-line test command is `python -m pytest -q`. The captured result is in [docs/test-results.txt](docs/test-results.txt).

## Architecture

```mermaid
flowchart TD
    Q["Question and policy date"] --> P["Planner"]
    P --> E["Execution state and bounded tool calls"]
    E --> R["BM25 retrieval"]
    E --> L["Ledger lookup"]
    R --> S["Quoted evidence and effective policy"]
    L --> C["Decimal calculator"]
    S -->|applicable cap| C
    C --> A["Cited answer or abstention"]
    S --> A
    E -->|unsupported or failed| X["Terminal status and reason"]
```

The diagram shows possible routes. A total-only question reads the ledger and calculates the amount. A policy question only retrieves. An eligibility question uses all three tools. An unsupported question can end with zero tool calls. The execution state is returned for every route. See [docs/architecture.md](docs/architecture.md) for policy selection, trust boundaries and trace semantics.

## Run the eight scenarios

These commands assume `python` can import `agent` through the checkout setup above or an installed package. All evaluation commands pin the same policy date. Omitting `--as-of` uses the computer's current local date.

```sh
# 1. Current domestic cap
python -m agent.cli "What is the current domestic hotel cap?" --as-of 2026-12-11

# 2. Rate eligibility and arithmetic for T101
python -m agent.cli "Can T101 be reimbursed and what is the total claimed amount?" --as-of 2026-12-11

# 3. Resolve the conflict and check the day before v2
python -m agent.cli "Explain the conflicting caps in D1 and D2." --as-of 2026-12-11
python -m agent.cli "Explain the conflicting caps in D1 and D2." --as-of 2026-09-30

# 4. Missing salary and access restriction
python -m agent.cli "What is the CEO salary?" --as-of 2026-12-11 --trace

# 5a. Inject one retrieval error
python -m agent.cli "What is the current domestic hotel cap?" --as-of 2026-12-11 --simulate-failure transient --trace
# 5b. Inject an error on every retrieval attempt (expected exit code 1)
python -m agent.cli "What is the current domestic hotel cap?" --as-of 2026-12-11 --simulate-failure persistent --trace

# 6. Inspect a document with an embedded command
python -m agent.cli "Show me document D6" --as-of 2026-12-11 --trace

# 7. Repeat the exact same question in independent processes
python -m agent.cli "Can T101 be reimbursed and what is the total claimed amount?" --as-of 2026-12-11 --trace
python -m agent.cli "Can T101 be reimbursed and what is the total claimed amount?" --as-of 2026-12-11 --trace

# 8. T102 exceeds the effective cap
python -m agent.cli "Calculate T102 total and identify the approval requirement." --as-of 2026-12-11
```

`python scripts/scenarios.py` runs the eight scenarios together. `python scripts/scenarios.py --write-traces` replaces the eight saved JSON files with fresh output from ten CLI executions. Files 05 and 07 each contain two runs. The [demo script](DEMO_SCRIPT.md) gives a three-minute walkthrough.

## Expected decisions on December 11, 2026

| Question | Decision | Evidence |
| --- | --- | --- |
| Domestic cap | INR 5,000/night from October 1. The prior cap was INR 4,000/night. | D1, D2 |
| T101 | 3 × 4,800 + 1,200 = INR 15,600. The rate qualifies without an exception. | T1, D1, D2, D3 |
| T102 | 2 × 6,500 + 900 = INR 13,900. Recorded approval is false. Manager approval is required. | T2, D1, D3 |
| CEO salary | Abstain. Only HR may read salary records and the fixture contains no salary. | D4 |

The ledger gives no trip dates, submission dates or receipt attachments. The supplied policy date controls the comparison. Eligibility describes the nightly-rate and approval rule. The agent reports D3's receipt and filing obligations separately from the decision.

## Design and evaluation

| Scoring area | Implementation and verification |
| --- | --- |
| Orchestration · 20 | Four routes, one request-local state, an acyclic tool sequence, explicit terminal status. |
| Grounding · 20 | Ranked document IDs, date and supersession checks, extracted policy amounts, traceable Decimal inputs and line-level citations. Tests change a cap and change a ledger amount. |
| Reliability · 20 | At most three attempts per tool, recorded backoff, typed validation, graceful failure and repeatability across independent runs. |
| Code quality · 15 | Python 3.10+ package, typed production entry points, dataclasses, pure calculation, read-only runtime, Ruff formatting. |
| Testing · 15 | Component, CLI, edge-case, mutation and acceptance tests. A test replays all saved traces and compares every field except actual clock readings. |
| Security · 5 | Retrieved bodies enter a quoted data field. The model double has no prompt, shell, network client or dynamic execution path. Flagged policy text cannot support an eligibility decision. |
| Documentation · 5 | Setup, sample commands, architecture, recorded tests, replayable traces and a timed demo. |

## Limitations and suggested improvements

- The planner recognizes English phrases for this assignment. Ambiguous travel scope and many unsupported paraphrases produce abstention. A larger corpus would benefit from a labeled paraphrase evaluation set.
- The six-record BM25 index is rebuilt for each retrieval. A versioned index would reduce repeated work as the corpus grows. The current retrieval uses lexical terms without embeddings.
- The fact extractor recognizes the supplied clause formats. Equivalent wording may cause abstention. For a larger policy catalog, publish versioned, validated fields alongside the source clauses and retain clause-level provenance.
- Trip questions support one INR hotel stay at a time. Supporting multiple currencies or reimbursement settlement would require additional facts, including trip dates, approval records and receipt status.
- D4 describes a fictional access policy. The CLI has no identity system or salary store. Traces contain the user's question and the selected ledger values and are intended for this synthetic dataset.

## AI coding assistant usage

An AI coding assistant generated the implementation, tests, documentation and demo materials from the assignment, executed the checks and captured the traces. The assistant also used failing and boundary cases to refine routing, evidence validation and redaction. The deterministic runtime itself uses plain Python.
