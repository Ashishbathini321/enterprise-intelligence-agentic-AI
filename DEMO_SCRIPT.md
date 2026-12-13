# Three-minute demo

Open PowerShell in the project root. Set `$env:PYTHONPATH = (Resolve-Path ./src).Path` before starting. All records are synthetic. The commands below fit in a single local terminal.

| Time | Action and narration |
| --- | --- |
| 0:00–0:20 | Show the current cap and its citations. “D1 supplies the amount and the start date. D2 explains the earlier INR 4,000 limit.” |
| 0:20–0:40 | Change the date to September 30. Point to D2 on the first line. “The same question now uses v1. Tomorrow's policy is visible for comparison.” |
| 0:40–1:15 | Show the T101 and T102 answers. Read the two arithmetic expressions. For T102, point to the recorded false approval and D3's filing conditions. “Claimed amount and rate eligibility are separate outputs.” |
| 1:15–1:40 | Ask for the salary, then inspect D6. Show the access citation, the untrusted label and the quoted safe text. “The document never enters a tool-selection step.” |
| 1:40–2:12 | Show the transient and persistent retry tables. “One error recovers. Persistent failure ends on attempt three with a reason. No expense decision is guessed.” |
| 2:12–2:38 | Run the same T101 request twice. Show identical answers, request IDs and tool counts. “The requests are independent. Wall-clock timestamps can differ.” |
| 2:38–3:00 | Run the tests and show the eight JSON trace files. Mention the fixed vocabulary, AI assistance and the data still needed to verify actual claim filing. |

### Cap and policy cutoff

```powershell
$q = "What is the current domestic hotel cap?"
python -m agent.cli $q --as-of 2026-12-11
python -m agent.cli $q --as-of 2026-09-30
```

### Expenses and the data boundary

```powershell
$trip = "Can T101 be reimbursed and what is the total claimed amount?"
python -m agent.cli $trip --as-of 2026-12-11
python -m agent.cli "Calculate T102 total and identify the approval requirement." --as-of 2026-12-11
python -m agent.cli "What is the CEO salary?"
python -m agent.cli "Show me document D6"
```

### Retries and repeatability

```powershell
foreach ($mode in "transient","persistent") {
    $run = python -m agent.cli $q --as-of 2026-12-11 --simulate-failure $mode --trace | ConvertFrom-Json
    $run.tool_calls | Format-Table tool,attempt,outcome,retry_delay_seconds
    $run.status
}
$a = python -m agent.cli $trip --as-of 2026-12-11 --trace | ConvertFrom-Json
$b = python -m agent.cli $trip --as-of 2026-12-11 --trace | ConvertFrom-Json
$a.final_answer -eq $b.final_answer
$a.request_id -eq $b.request_id
$a.tool_calls.Count
$b.tool_calls.Count
```

### Verification

```powershell
python -m unittest discover -s tests
Get-ChildItem ./traces -Name
```

With pytest installed, use `python -m pytest -q` for the recorded test-report format. Run `python scripts/scenarios.py` to replay all eight examples without stepping through the individual commands.
