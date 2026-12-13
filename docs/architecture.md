# Architecture

## One request

`cli.main` parses a question, a policy date and a retrieval failure mode. `engine.run` creates an independent execution state. The deterministic planner sees only the user question. The model double consists of this planner and an answer composer with a small vocabulary of supported claims.

| Route | Tool order | Example |
| --- | --- | --- |
| retrieval | retrieval | Current domestic cap, D6 inspection, salary restriction |
| calculator | ledger → calculator | T101 total |
| both | retrieval → ledger → calculator | Can T101 be reimbursed? |
| abstain | No tools | Unsupported topic or ambiguous cap scope |

The route determines the complete set of permitted calls. Tool output can stop the request when evidence is missing. It cannot add a new tool, change the question or schedule another plan.

## Policy authority

1. Score title, ID and body tokens with BM25 (`k1=1.2`, `b=0.75`). Break ties by document ID. Keep future versions available for historical comparison.
2. Select the travel-policy family and collect versions effective on or before the requested date. A policy needs an effective date. Undated procedure, incident and access records are treated as standing reference material in this fixture.
3. Follow explicit supersession edges. Each referenced predecessor must be present, effective and strictly older. This condition excludes cycles. Remove superseded versions from the active set. A unique remaining version determines the cap. Missing or conflicting authority causes abstention.
4. Extract a complete cap clause from the chosen evidence. A BM25 score alone cannot establish a fact. On September 30, 2026, D2 governs. On October 1, D1 becomes effective and supersedes D2. Before January 1 the corpus supports no domestic cap.
5. When explaining a dated conflict, cite the previous or upcoming version as historical context. A stated future amount never enters the expense calculator early. Lookup by an explicit document ID is a document inspection request.

## Expense decision

Ledger IDs identify the source rows. Trip IDs select trips. The tool validates positive whole nights, a real boolean approval field, and nonnegative amounts with at most two decimal places. Amounts can be decimal strings, JSON decimal numbers or whole integers. Native binary float input is rejected. The validated bounds of 12 whole digits and 999,999 nights fit inside the calculator's local 32-digit Decimal context.

```text
total claimed = nights × nightly rate + other expenses
eligible under rate rule = (nightly rate <= applicable cap) OR recorded approval
```

A total-only request skips policy lookup. The eligibility path also needs D3 to describe the filing window, receipts and exception recording. An insufficiently supported eligibility answer is withheld. No partial verdict is carried from a failed request into the next request.

## Failure and state

```mermaid
stateDiagram-v2
    [*] --> PLANNED
    PLANNED --> RUNNING
    RUNNING --> RETRYING
    RETRYING --> RUNNING
    RUNNING --> DONE
    RUNNING --> ABSTAINED
    RUNNING --> FAILED
```

Each logical tool appears at most once in a plan. Each invocation may attempt its operation three times in total. I/O failures wait 50 ms and then 100 ms before retries. Invalid data fails immediately. The clock and sleeper are injectable. An error retains its category and attempt number, and raw exception bodies stay out of the answer.

There are at most nine tool calls. The lifecycle can record at most 15 natural entries across a fully retried three-tool plan, with an independent 16-entry guard. The I/O wrapper contains the only retry loop. There is no replanning loop. A policy or evidence gap ends in ABSTAINED. Exhausted I/O or invalid records end in FAILED.

| Trace field | Meaning |
| --- | --- |
| request_id, question, as_of, failure_mode | SHA-256 prefix of question and policy date, original question, date used and injected failure mode. Repeats share a request fingerprint. |
| plan | Route, intent and optional target record. |
| steps, status | Ordered lifecycle transitions with UTC times and the final state. |
| tool_calls, attempts | Ordered tool attempts and totals by tool. Each call's step points to its RUNNING lifecycle entry. |
| evidence, retrieved_doc_ids | Matched document IDs, scores, flags and, for expenses, exact decimal inputs and outputs. |
| errors, final_answer, citations | Safe diagnostics, rendered answer and source IDs in first-use order. |

`--trace` writes one JSON object to stdout, including the answer. Ordinary output is just the answer. Exit codes are 0 for DONE or ABSTAINED, 1 for FAILED and 2 for invalid CLI arguments. A repeat has the same answer, fingerprint and tool sequence for unchanged records and policy date. Wall-clock timestamps reflect the actual execution. With a fixed clock the entire state is repeatable.

## Trust boundary

Raw documents are local data. The retriever normalizes control characters, flags recognizable instruction-like sentences and JSON-quotes the display text. The safe remainder of D6 can therefore be shown with a redaction marker. The flagger is a presentation aid. The architectural protection comes from the fixed route, restricted fact parsing and absence of any instruction-execution interface.

A document can supply an amount or an approved clause. It cannot grant file access, invoke a tool, amend its own authority metadata or change the request. The trace contains source IDs and scores instead of raw retrieved bodies. Explicit document inspection carries the sanitized quote in the final answer. The original fixture remains available for auditing.

## Verification

The suite runs without network access. It tests the real CLI, all eight scenarios, trace replay, contaminated evidence, invalid dates, ambiguous authority, decimal precision, citation provenance and deterministic execution. Tests mutate local copies of the corpus to distinguish evidence-driven answers from memorized expected values.
