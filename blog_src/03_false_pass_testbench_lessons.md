# Why PASS Was Not Really PASS: Lessons from False-Positive Testbenches: My Experiences From The Past: Sweat To Register To Reality

**Category:** Verification Methodology · **Level:** Intermediate · **Read time:** 9 min
**Related:** [01 Directed-test bring-up](01-soc-bringup-directed-tests.html) · [02 AXI-to-AHB lane bug](02-axi-ahb-lane-bug-debug.html) · [17 Regression summary signal-to-noise](17-regression-summary-signal-to-noise.html) · [18 Status register truthiness](18-status-register-truthiness.html) · 128 Regress log format contract · 70 GPIO walk pass marker

## Hook
Green text in a terminal is not proof. One of our commits is titled, word for word, "Fix AXI/AHB MMIO zero write-readback and GPIO TB false passes."
The testbench had been sampling store data at the wrong moment and comparing GPIO reads against a pin nobody was driving. It was green, and it was measuring the wrong thing.

## At a Glance
- **Problem:** runs reported PASS (or at least not FAIL) while the data they claimed to check was never really compared.
- **Root causes:** activity-based pass criteria in CPU-only mode, monitors that sampled `wdata` at AW time instead of on the W beat, GPIO readback compared against a floating `inout`, a generic directed pass emitted after any testcase that did not `$fatal`, and parser fallbacks that accepted any `[PASS]` substring.
- **Fix:** fatal checks at every data boundary, W-beat and strobe-lane sampling, compare against the TB's own expectation (or the driven value, not the pad), and one structured result line. In the newer tree, a parser that accepts only `TEST PASS` / `TEST FAIL` or an explicit exit code.
- **Result:** UNKNOWN is a failure. The summary's `OVERALL` is PASS only if there are zero FAIL and zero UNKNOWN rows and at least one PASS.

## Context
In the SoC64 Simple RISC-V tree (now archived), `ASIC_Simulation/tb/tb_asic_top.sv` has three run modes, and each has its own pass rule:

| Mode | How it is selected | What decides PASS |
|------|--------------------|-------------------|
| Directed-only | `+DIRECTED_ONLY` | Testcase returns without `$fatal`. The TB then prints `[TB][RESULT] TEST PASS: directed` |
| CPU-only, slot tests | `+CPU_ONLY` with `TESTCASE_AHB_UART_GPIO_SLOTS` or `..._SLOT_MATRIX_GPIO/UART` | TB monitor activity flags, plus (after the fix) fatal byte checks on the W beat |
| CPU-only, other tests | `+CPU_ONLY` | GPIO marker written by firmware: `0xA5` gives `[TB][RESULT] PASS`, `0x5A` gives `FAIL`, neither gives `UNKNOWN` |
| Legacy (neither) | plain `make simulate` | Directed tasks while the core also fetches. A stress mode, not a verdict |

Downstream, the `ASIC_RTL/Makefile` regress loops grep each log for a per-test console line, and `scripts/regress_summary.py` writes `cpu_regress_summary.txt` / `directed_regress_summary.txt` with an `OVERALL:` line. A false pass can enter at any of these layers.

**Figure 1: Where a verdict is made, layer by layer.**

```mermaid
flowchart LR
  TC["tc_*.svh checks<br/>tb_check_*_fatal"] --> TOP["tb_asic_top.sv<br/>mode logic + monitors"]
  FW["CPU firmware<br/>test_pass / test_fail<br/>GPIO 0xA5 / 0x5A"] --> TOP
  TOP --> LOG["Simulation log<br/>[TB][CHECK] and [TB][RESULT]"]
  LOG --> MK["Makefile regress loop<br/>console RESULT line"]
  LOG --> PY["regress_summary.py<br/>PASS / FAIL / UNKNOWN per test"]
  PY --> SUM["*_regress_summary.txt<br/>OVERALL line"]
  SUM --> CI["CI gate"]
```

## How It Works
**Checkers.** `tb_helpers.sv` has two families of checks. Both log `[TB][CHECK] <name>: expected=... actual=... PASS|FAIL`.

```systemverilog
// Log only, never stops the run; silent under +QUIET_CHECKS
function automatic void tb_check_u32(input string check_name,
                                     input logic [31:0] actual,
                                     input logic [31:0] expected);
// Log, then $fatal on mismatch (directed testcase standard)
function automatic void tb_check_u8_fatal (string check_name, logic [7:0]  actual, logic [7:0]  expected);
function automatic void tb_check_u32_fatal(string check_name, logic [31:0] actual, logic [31:0] expected);
function automatic void tb_check_axi_ok   (string check_name, logic [1:0]  resp);   // expects 2'b00
```

**Result lines.**

```
[TB][RESULT] TEST PASS: <name>
[TB][RESULT] TEST FAIL: <name>: <reason>
[TB][RESULT] PASS (GPIO marker 0xA5)                         // CPU-only
[TB][RESULT] UNKNOWN (no GPIO pass/fail marker 0xA5/0x5A)    // CPU-only
```

**Summary rule** (both trees):

```python
overall = "PASS" if n_fail == 0 and n_unk == 0 and n_pass > 0 else "FAIL"
```

So UNKNOWN does block the summary. The weak spot was earlier: the rules that decide whether a single log is PASS. Here is the archived tree's directed parser, in order:

| Order | Pattern | Verdict |
|-------|---------|---------|
| 1 | `[TB][RESULT] TEST PASS` | PASS |
| 2 | `[TB][RESULT] TEST FAIL` | FAIL |
| 3 | `$fatal` or `[FAIL]` | FAIL |
| 4 | simulator error | FAIL |
| 5 | any `[PASS]` and no `[FAIL]` | **PASS ("n [PASS] message(s)")** |
| 6 | `$finish` without a marker | UNKNOWN |

The archived CPU parser has similar fallbacks: `[PASS] in log` and `[SIM-LOG] Exit code: 0` both map to PASS.

**Figure 2: Archived directed log parser: the fallback that lets a bare `[PASS]` through.**

```mermaid
flowchart TD
  L["Directed log"] --> P1{"TEST PASS line?"}
  P1 -- "yes" --> PASS1["PASS"]
  P1 -- "no" --> P2{"TEST FAIL line?"}
  P2 -- "yes" --> FAIL1["FAIL"]
  P2 -- "no" --> P3{"fatal or FAIL tag?"}
  P3 -- "yes" --> FAIL2["FAIL"]
  P3 -- "no" --> P4{"simulator error?"}
  P4 -- "yes" --> FAIL3["FAIL"]
  P4 -- "no" --> P5{"any PASS tag and no FAIL tag?"}
  P5 -- "yes" --> RISK["PASS from substring count<br/>(false-pass risk)"]
  P5 -- "no" --> UNK["UNKNOWN<br/>(counts as OVERALL FAIL)"]
```

## Failure / Debug Story
These are the failure modes we actually hit, or found sitting in the code.

**1. Payload sampled at AW time.** The CPU-only monitor used to capture the GPIO and UART "written value" when `AWVALID && AWREADY` fired, reading `core_wdata` at that moment. The fix commit (13 Jul 2026) moved this to the W handshake and added the comment "Do not treat AW-time wdata as authoritative — narrow SW @ +4 places bytes in upper lanes." The byte is now picked from the lowest set `wstrb` lane. That same monitor detects the firmware's `0xA5` / `0x5A` markers, so the verdict itself depended on this sampling.

**2. Comparing against a floating pin.** The GPIO IN readback check compared `rdata` with `gpio[7:0]`, the top-level `inout`. The fixed code prefers "last DATA write expect" and falls back to `gpio_drv` (the driven value exported from `asic_top`), with the note "not floating inout". For `TESTCASE_AXI_AHB_SLOT_MATRIX_GPIO`, a mismatch is now `$fatal`.

**3. Activity is not correctness.** For the slot tests, CPU-only PASS began as "the CPU touched UART and GPIO". It is now stricter: `cpu_ahb_uart_wr_count == 5`, `cpu_ahb_gpio_data_wr_count == 5`, and each written byte is checked with `tb_check_u8_fatal` against the expected pattern on the W beat. The readbacks themselves are still checked by firmware (`cpu_check_eq8` calls `test_fail()` and writes `0x5A`), not by the TB.

**4. The generic directed pass.** After `run_selected_testcase()` returns, the TB unconditionally calls `tb_report_test_pass("directed")`. That is only honest if every check inside is fatal. The non-fatal `tb_check_u32` / `tb_check_behaviour` print FAIL and keep going. The testcases we inspected pair them with an explicit `$fatal`, but nothing enforces that. One line in `tc_interrupt_routing.svh` is `tb_check_behaviour("Assert ext_interrupts[0] -> PLIC pending", 1'b1)`: a log line that always says PASS, because its argument is a constant.

**5. `+QUIET_CHECKS` is quieter than you think.** It suppresses `[TB][CHECK]` lines by returning early from the non-fatal checkers. A failing non-fatal check therefore prints nothing at all. The fatal variants still stop the run, so quiet mode is only safe for fatal-style testcases.

**Figure 3: How the GPIO marker check read the wrong data (before the fix).**

```mermaid
sequenceDiagram
  participant FW as Firmware
  participant C as Core AXI port
  participant M as TB monitor (old)
  participant G as GPIO slave
  FW->>C: store 32-bit to GPIO
  C->>G: AW handshake, aligned address
  M->>M: sample core_wdata at AW time, take byte 0
  C->>G: W beat with real bytes in the strobed lane
  G-->>C: B response OKAY
  Note over M: marker and expect value came from the AW-time snapshot
  FW->>C: load GPIO IN at +0x8
  C->>G: AR then R
  M->>M: compare rdata with gpio pad (inout, may float)
  Note over M: compare against wrong reference, green without a real check
```

## What Changed

| Layer | Before | After |
|-------|--------|-------|
| Write sampling in monitor | `core_wdata` at AW handshake | W handshake, byte from lowest set `wstrb` lane |
| GPIO readback reference | `gpio[7:0]` pad (`inout`) | Last DATA write expect, else `gpio_drv` |
| Slot-test CPU-only PASS | Activity flags | Activity + exact write counts (5/5) + fatal byte compare on W |
| Directed checks | Mixed `$display("[PASS]")` | `tb_check_*_fatal` + `tb_check_axi_ok` at every beat |
| Directed parser (archived tree) | TEST PASS, else bare `[PASS]` count | Unchanged in the archive. Risk documented here |
| Directed parser (CVA6 tree, `soc/scripts/regress_summary.py`) | (same lineage) | TEST PASS / TEST FAIL, else non-zero sim exit, `[TB][CHECK] ... FAIL`, sim error or `[FAIL]`, else UNKNOWN. No bare-`[PASS]` path |
| CPU parser (CVA6 tree) | `[PASS] in log`, sim exit 0 accepted (archived) | `[CPU-ONLY] EXIT_CODE`, TEST PASS/FAIL, UART markers, else UNKNOWN |
| Summary | `OVERALL` needs 0 FAIL, 0 UNKNOWN, more than 0 PASS | Same rule, kept |

**Figure 4: Strict verdict pipeline, as in the newer tree.**

```mermaid
flowchart TD
  A["Log"] --> B{"TB RESULT line:<br/>TEST PASS or TEST FAIL?"}
  B -- "TEST PASS" --> P["PASS"]
  B -- "TEST FAIL" --> F["FAIL"]
  B -- "none" --> C{"SIM-LOG exit code non-zero?"}
  C -- "yes" --> F
  C -- "no" --> D{"TB CHECK FAIL, simulator error,<br/>or FAIL tag?"}
  D -- "yes" --> F
  D -- "no" --> U["UNKNOWN"]
  P --> S["Summary row"]
  F --> S
  U --> S
  S --> O{"0 FAIL and 0 UNKNOWN<br/>and at least 1 PASS?"}
  O -- "yes" --> OK["OVERALL: PASS"]
  O -- "no" --> NOK["OVERALL: FAIL"]
```

## Repro / Checklist
From `SoC64/Archive/Simple_RISCV_System`:

```bash
make -C ASIC_RTL directed-regress            # ends with regress-summary-directed
make -C ASIC_RTL regress-summary-directed    # re-parse existing logs only
make -C ASIC_RTL cpu-regress                 # ends with regress-summary-cpu
grep -n "OVERALL" ASIC_Simulation/artifacts/*_regress_summary.txt
```

- [ ] Never ship on a bare `[PASS]` grep. Require `[TB][RESULT] TEST PASS` (directed) or an explicit firmware result (CPU).
- [ ] Open the summary and read the **Reason** column. "n [PASS] message(s)", "[PASS] in log" or "sim exit code 0" means the strict marker was missing.
- [ ] Every non-fatal `tb_check_*` must be followed by its own `$fatal`, or replaced with the `_fatal` variant.
- [ ] Search for checks whose condition is a constant (`1'b1`).
- [ ] Sample write payloads on the W beat, by strobe lane, never at AW.
- [ ] Compare readbacks against what the TB wrote or what the RTL drives, never against a pad that might float.
- [ ] Do not run fatal-free testcases with `+QUIET_CHECKS`.
- [ ] Add one negative run that must FAIL, for example a deliberately wrong expected value, to prove the checks are live.

## Lessons
1. **A testbench proves what it asserts, not what you hope happened.** If the only assertion is "simulation ended", you have an expensive random number generator.
2. **Sample where the data is.** On AXI, the payload lives on the W beat, in the strobed lane. AW-time `wdata` is a coincidence.
3. **Your reference must be driven.** Comparing against a floating `inout` turns X/Z semantics into a coin toss.
4. **A generic PASS needs universal fatals.** If the TB prints PASS whenever a task returns, every check in that task must be able to stop the run.
5. **Fallbacks are where false passes live.** Each "if nothing else matched, accept `[PASS]`" rule is a door. The newer parser closes it, and the "Reason" column shows which door a pass came through.
6. **Quiet mode must never hide failures.** Silence non-fatal checks only if they cannot fail silently.

## CTA
Open your latest passing log. Find the exact string your CI uses to declare success. Then find the data check that justifies it. If you cannot point to a fatal compare within the same test, you have a false-pass risk. What is the most convincing false green you have seen?
