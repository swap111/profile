# Regression Summary: Turning Log Noise into Signal: My Experiences From The Past: Sweat To Register To Reality

**Category:** Verification Infrastructure / CI · **Level:** Intermediate · **Read time:** 9 min
**Related:** [03 False-pass testbench lessons](03-false-pass-testbench-lessons.html) · [14 Lessons from failed sim runs](14-lessons-from-failed-sim-runs.html) · [19 Verification helper design](19-verification-helper-task-design.html) · [23 Reproducible debug loops](23-reproducible-debug-loops.html) · [24 CI for hardware regressions](24-ci-for-hardware-regressions.html) · 128 Regress log format contract

## Hook
Take a CPU test whose firmware never writes a pass or fail marker. The testbench prints `[TB][RESULT] UNKNOWN`. In our archived flow, the regress console then printed UNKNOWN and the summary file printed PASS.
Both tools read the same log. They disagreed because a third tool had written a line into it.

## At a Glance
- **Problem:** dozens of logs, each with many `[PASS]` sub-steps, and a CI gate that only reads one `OVERALL:` line per summary file.
- **Root cause:** in the archived tree, the log epilogue appended `[TB][RESULT] TEST PASS` whenever the simulator exited 0, even after the TB had printed `UNKNOWN`. The CPU parser checked for `TEST PASS` before it checked for `UNKNOWN`.
- **Fix:** in the current tree, the epilogue checks for `UNKNOWN` first and writes `TEST FAIL` for a CPU run that ended without a marker. The summary counts UNKNOWN and missing logs as failures, and exits non-zero.
- **Result:** one line per summary file is enough for CI, and a detailed report next to it lists the expected-vs-actual checks for each test.

## Context
The simple-core SoC64-M tree (archived 23 Sep 2026) writes one log per test into `ASIC_Simulation/artifacts/`. `scripts/regress_summary.py` reads them and writes two files: `cpu_regress_summary.txt` and `directed_regress_summary.txt`. Azure CI then greps for `OVERALL: FAIL`.

Log names are fixed by the Makefile, so the parser never has to search:

```text
tb_asic_top_VERILATOR_CPU_ONLY_<test>.log          (CPU firmware tests)
tb_asic_top_VERILATOR_DIRECTED_ONLY_<NAME>.log     (directed testcases)
```

**Figure 1: From logs to one gate line.**
```mermaid
flowchart LR
    T1["tc_*.svh directed runs"] --> L["artifacts/*.log<br/>one per test"]
    T2["test_*.c CPU runs"] --> L
    E["sim_log_record.sh epilogue"] --> L
    L --> P["scripts/regress_summary.py<br/>--mode cpu or directed"]
    P --> S1["cpu_regress_summary.txt"]
    P --> S2["directed_regress_summary.txt"]
    S1 --> G["CI step:<br/>grep OVERALL: FAIL"]
    S2 --> G
    P -->|"exit 1 unless OVERALL PASS"| MK["make cpu-regress / directed-regress"]
```

## How It Works
**Who writes the verdict line.** Three places write `[TB][RESULT]`:

| Writer | When | Line |
|--------|------|------|
| `tb_asic_top.sv` directed path | testcase returned without `$fatal` | `[TB][RESULT] TEST PASS: directed` |
| `tb_asic_top.sv` CPU-only path | after `CPU_ONLY_CYCLES` | `PASS (GPIO marker 0xA5)`, `FAIL (GPIO marker 0x5A)` or `UNKNOWN (no GPIO pass/fail marker 0xA5/0x5A)` |
| `sim_log_record.sh` epilogue | after the simulator exits | adds `TEST PASS` (exit 0) or `TEST FAIL` with the last fatal line (exit non-zero) if missing |

Firmware sets the marker through `test_pass()` / `test_fail()` in `software/drivers/test_api_methods_common.h`, which print `[PASS]`/`[FAIL]` on the UART and write `0xA5`/`0x5A` to `GPIO_DATA`.

**How the parser decides.** `parse_directed_log` looks for `[TB][RESULT] TEST PASS`, then `TEST FAIL`, then any `[FAIL]` or simulator error, then falls back to counting bare `[PASS]` lines, then UNKNOWN. `parse_cpu_log` has a longer ordered list (simulator error, `[TB][RESULT] FAIL`, fatal, 0x5A marker, `[TB][RESULT] PASS`, `TEST PASS`, `UNKNOWN`, 0xA5 marker, UART lines, bare `[PASS]`, exit code 0). First match wins.

**How the summary decides.**

```python
overall = "PASS" if n_fail == 0 and n_unk == 0 and n_pass > 0 else "FAIL"
...
return 0 if overall == "PASS" else 1
```

A missing log becomes `FAIL  missing log`. An empty list cannot pass (`n_pass > 0`). The real file looks like this (from the current tree's artifacts):

```text
Directed Regression Summary
Generated: 2026-09-08 09:17:56 UTC
Simulator: verilator
Total: 22  Pass: 22  Fail: 0  Unknown: 0
OVERALL: PASS
```

**Figure 2: CPU-run verdict path in the archived tree.**
```mermaid
sequenceDiagram
    participant FW as Firmware
    participant TB as tb_asic_top
    participant EP as Epilogue
    participant PY as parse_cpu_log
    FW->>TB: runs, never writes 0xA5 or 0x5A
    TB->>TB: CPU_ONLY_CYCLES elapse
    TB->>TB: print RESULT UNKNOWN, then finish with exit 0
    EP->>EP: exit 0 and no TEST PASS text found
    EP->>TB: append RESULT TEST PASS line to the log
    PY->>PY: TEST PASS rule matches before UNKNOWN rule
    PY-->>PY: status PASS
```

## Failure / Debug Story
The CPU regress loop in `ASIC_RTL/Makefile` prints a one-line result per test by grepping for `[TB][RESULT] PASS`, then `FAIL`, then `UNKNOWN`. The appended line reads `[TB][RESULT] TEST PASS`, which does not contain the substring `[TB][RESULT] PASS`, so the console correctly printed UNKNOWN for a test without a marker.

The summary script reached the opposite verdict for the same log. In `parse_cpu_log`, the `TEST PASS` rule sits above the `UNKNOWN` rule, and the epilogue had just added a `TEST PASS` line because the exit code was 0. The result: a console that said UNKNOWN, a summary that said PASS, and a CI gate that only reads the summary.

The current tree fixes it at the source. Its `sim_log_record.sh` epilogue looks for `[TB][RESULT] UNKNOWN` first; for a cpu-only run it writes `[TB][RESULT] TEST FAIL: cpu-only finished without GPIO pass/fail marker (0xA5/0x5A)`, and for a directed run `TEST FAIL: directed finished without TEST PASS/FAIL in log`.

Two other noise sources we removed along the way:

- **Bare `[PASS]` lines.** Sub-steps print things like `[PASS] xAI AI Engine CSR readback completed`. They are progress, not verdicts, so the parser only falls back to them when no `[TB][RESULT]` line exists.
- **Stale logs.** Each run's prologue truncates its own log before writing, and a test whose log is missing counts as FAIL. An old green log cannot stand in for a run that never happened.

**Figure 3: Where the two verdicts split.**
```mermaid
flowchart TD
    A["Log contains RESULT UNKNOWN<br/>exit code 0"] --> B["Archived epilogue:<br/>append TEST PASS"]
    B --> C["Makefile console grep<br/>for RESULT PASS"]
    B --> D["regress_summary.py<br/>TEST PASS rule first"]
    C --> C1["Console: UNKNOWN"]
    D --> D1["Summary: PASS"]
    D1 --> E["CI reads summary only:<br/>false green"]
    A --> F["Current epilogue:<br/>UNKNOWN check first"]
    F --> G["append TEST FAIL"]
    G --> H["Summary: FAIL<br/>CI red"]
```

## What Changed

| Item | Archived tree | Current tree |
|------|---------------|--------------|
| CPU run with no marker | epilogue appends `TEST PASS`; summary PASS | epilogue appends `TEST FAIL`; summary FAIL |
| Directed run with no verdict | epilogue appends `TEST PASS` on exit 0 | `TEST FAIL: directed finished without TEST PASS/FAIL` if UNKNOWN is present |
| Summary content | status, test, reason, log name | same, plus a companion `*_regress_report.txt` with each test's `[TB][CHECK]` lines, seed, plusargs and reproduce command |
| Gate | `grep -q 'OVERALL: FAIL'` | same, plus "summary file missing" is an error |
| UNKNOWN | counted, but could be masked upstream | counted and cannot be masked by the epilogue |

**Figure 4: The log grammar as a contract.**
```mermaid
flowchart LR
    G1["TB: exactly one RESULT line<br/>TEST PASS or TEST FAIL"] --> G2["Wrapper: never overwrite<br/>an UNKNOWN with PASS"]
    G2 --> G3["Parser: RESULT lines first,<br/>fallbacks last"]
    G3 --> G4["Summary: UNKNOWN and missing<br/>count as failures"]
    G4 --> G5["CI: one grep per summary,<br/>fail if a summary is missing"]
```

## Repro / Checklist
From `ASIC_RTL/` of the archived tree:

```bash
make directed-regress                 # runs all non-xAI tc_*.svh, then the summary
make cpu-regress-fast                 # 5 CPU tests at 1.5M cycles, then the summary
make regress-summary-cpu              # re-parse existing logs only
make regress-summary-directed
```

Direct call (same as the Makefile):

```bash
python3 ../scripts/regress_summary.py --mode cpu --simulator VERILATOR \
  --artifacts ../ASIC_Simulation/artifacts --tests gpio_walk uart_hello
```

- Read the `OVERALL:` line first, then only the non-PASS rows.
- Treat UNKNOWN as a failure everywhere: console, summary, CI.
- Grep your logs for verdict lines written by anything other than the TB. Each one is a place a false green can enter.
- Make the CI step fail when an expected summary file is missing, not only when it says FAIL.
- Keep the log naming in the Makefile (`SIM_LOG_TAG`) and the parser in the same review.

## Lessons
1. A regression summary is a compiler for your logs. Write the grammar down: one verdict line per test, written by the TB.
2. Wrappers that "helpfully" add a verdict are dangerous. If the TB said UNKNOWN, nothing downstream may turn it into PASS.
3. Rule order in a parser is policy. Put the most specific verdict first and the fallbacks last.
4. UNKNOWN and "missing log" are failures. A gate that only fails on FAIL will go green on silence.
5. When the console and the summary disagree, trust neither until you know which one is wrong.

## CTA
Open your latest regression summary and pick one PASS row. Open its log and find the line that made it PASS. If that line was not written by the testbench, fix the wrapper before the next merge.
