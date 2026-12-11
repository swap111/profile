# Lessons from Failed Simulation Runs: Reading the Log Before the Waveform: My Experiences From The Past: Sweat To Register To Reality

**Category:** Verification / Debug · **Level:** Intermediate · **Read time:** 8 min
**Related:** [02 AXI-AHB lane bug](02-axi-ahb-lane-bug-debug.html) · [03 False-pass testbench lessons](03-false-pass-testbench-lessons.html) · [17 Regression summary](17-regression-summary-signal-to-noise.html) · [22 RTL vs TB vs bridge triage](22-rtl-vs-tb-vs-bridge-triage.html) · [23 Reproducible debug loops](23-reproducible-debug-loops.html)

## Hook
The most expensive sim run is the one that prints PASS and teaches you nothing. The second most expensive is the one that fails without telling you how to run it again.
On our SoC64 MCU-class SoC we learned to read the log first. Most of the time the answer was already in the first screen of text.

## At a Glance
- **Problem:** failures that looked like RTL bugs were often a stale bootrom, a TB monitor sampling the wrong beat, or a bridge lane, and people opened GTKWave before reading the log.
- **Root cause:** logs did not always carry the run's identity (testcase, bootrom, plusargs, the exact rebuild command).
- **Fix:** every Verilator run goes through `run_verilator_sim.sh`, which writes a `[SIM-LOG]` prologue and epilogue with a REPRODUCE line, and every failure path ends in `$fatal` with a `[FAIL]` tag.
- **Result:** a failure becomes a catalogue entry: symptom line, cause, guard. The waveform is the last tool, not the first.

## Context
This is the `asic_top` / `simple_riscv_core` tree (SoC64-M). It was archived on 23 Sep 2026 and is no longer in CI, but its flow carried over to the CVA6-based tree.

Every simulation is launched by `ASIC_RTL/Makefile` through a wrapper, so the log is built in three parts: prologue, simulator output, epilogue.

**Figure 1: Where a log line comes from.**
```mermaid
flowchart LR
    MK["ASIC_RTL/Makefile<br/>simulate / run-cpu-only"] --> RVS["scripts/run_verilator_sim.sh"]
    RVS --> PRO["sim_log_record.sh prologue<br/>seed, testcase, bootrom, plusargs, REPRODUCE"]
    RVS --> BIN["Vtb_asic_top<br/>(Verilator binary)"]
    BIN --> TB["tb_asic_top.sv + tb_helpers.sv<br/>[TB][CHECK] / [FAIL] / [TB][RESULT]"]
    BIN --> BR["bootrom.sv<br/>[bootrom] load messages"]
    RVS --> EPI["sim_log_record.sh epilogue<br/>exit code, REPRODUCE, verbosity help"]
    PRO --> LOG["artifacts/tb_asic_top_VERILATOR_TAG.log"]
    TB --> LOG
    BR --> LOG
    EPI --> LOG
```

## How It Works
The prologue is plain text. This is the header from a real directed run kept in `ASIC_Simulation/artifacts/` (path shortened):

```text
[SIM-LOG] Simulator: VERILATOR
[SIM-LOG] Run mode: directed-only
[SIM-LOG] Seed (run metadata): 0
[SIM-LOG] Note: RTL is deterministic; seed is for log correlation only unless you add custom +SEED handling.
[SIM-LOG] TESTCASE (Verilator define): TESTCASE_SANITY_PRECHECK
[SIM-LOG] SIM_LOG_TAG: DIRECTED_ONLY_SANITY_PRECHECK
[SIM-LOG] BOOTROM_HEX: .../ASIC_RTL/bootrom.hex
[SIM-LOG] SIM_PLUSARGS: +DIRECTED_ONLY +NO_VCD
[SIM-LOG] REPRODUCE from ASIC_RTL/:
[SIM-LOG]   cd .../ASIC_RTL && make simulate-directed-only SIMULATOR=VERILATOR TESTCASE=TESTCASE_SANITY_PRECHECK SIM_LOG_TAG=DIRECTED_ONLY_SANITY_PRECHECK SIM_PLUSARGS="+DIRECTED_ONLY +NO_VCD"
```

The tags that matter when you read a failure:

| Tag | Written by | Meaning |
|-----|-----------|---------|
| `[SIM-LOG]` | `scripts/sim_log_record.sh` | Run identity, REPRODUCE line, exit code |
| `[bootrom]` | `ASIC_RTL/src/bootrom.sv` | Which hex was loaded, first word, warnings |
| `[TB][CHECK]` | `tb_helpers.sv` `tb_check_*` | Expected vs actual for one check |
| `[FAIL]` | `$fatal` paths in TB and helpers | Hard stop with context |
| `[TB][RESULT]` | `tb_asic_top.sv`, epilogue | Final verdict for the parser |
| `[AXI-ROUTE-AW/AR]` | `tb_asic_top.sv` monitor (`+VERBOSE_AXI_MON`) | Which AXI slot accepted the address |

The epilogue also closes a gap. If the simulator exits non-zero and no `[TB][RESULT] TEST FAIL` line exists, it appends one with the last `%Fatal` or `[FAIL]` line as the reason. A crash still produces a parseable verdict.

**Figure 2: Prologue, run and epilogue.**
```mermaid
sequenceDiagram
    participant MK as Makefile
    participant W as run_verilator_sim.sh
    participant R as sim_log_record.sh
    participant S as Vtb_asic_top
    participant L as Log file
    MK->>W: --log --testcase --bootrom --plusargs --stage-cmd
    W->>R: prologue
    R->>L: truncate, write SIM-LOG header and REPRODUCE
    R->>R: run stage command if given
    W->>S: launch binary with plusargs
    S->>L: bootrom, TB CHECK, FAIL, RESULT lines
    S-->>W: exit code
    W->>R: epilogue with exit code
    R->>L: add RESULT line if missing, then REPRODUCE and verbosity help
```

## Failure / Debug Story
These are failure classes we hit and the guard that now catches each one.

**1. Stale bootrom.** A CPU-only check failed because the TB was compiled for one testcase while `bootrom.hex` held another test's image. A comment in `sim_log_record.sh` records it: the log header used to *mention* the staging command without *running* it, so `TESTCASE_AXI_AHB_SLOT_MATRIX_GPIO` ran against a UART image. Now the prologue executes the stage command and stops with `[SIM-LOG] ERROR: bootrom stage command failed` if it fails. `bootrom.sv` also prints `rom[0] still zero after readmemh` or `rom[0] is jal x0,0 — CPU will stay at PC=0` when the hex is missing or empty.

**2. AXI write never completes.** `axi_lite_master_write` waits at most 500 cycles for `core_bvalid`. On timeout it releases its forces and calls `$fatal` with the address and the GPIO AW/W/B handshake state, so a hung bridge shows up as one line rather than a silent stall.

**3. TB monitor sampled the wrong beat.** The CPU-only monitor in `tb_asic_top.sv` read GPIO and UART write data at the AW handshake. A narrow store at +4 puts its bytes in the upper lanes of the W beat, so the AW-time `wdata` is not the payload. The July 2026 fix samples on W beats using the strobe lanes, and the fix commit names the symptom: "GPIO TB false passes".

**4. Directed passes, CPU reads 0.** This is the lane problem from article 02. Both paths returned AXI OKAY. The log alone could not separate them; `+VERBOSE_MMIO` (per-address trace) and the `wstrb` on the bridge could.

**5. Missing vendored module.** Verilator stops at elaboration when a module is not on the file list. The PULP debug module drop under `SoC64/IP/riscv_dbg/` keeps `debug_rom/` and `stubs/` next to `src/`, and `fifo_v3.sv` comes from `IP/common_cells/`. Treat the elaboration error as a list of files to vendor.

**Figure 3: Read the log in this order.**
```mermaid
flowchart TD
    A["Failing log"] --> B{"SIM-LOG ERROR<br/>in prologue?"}
    B -- yes --> B1["Stage or tool problem<br/>fix the flow, not RTL"]
    B -- no --> C{"bootrom WARNING<br/>rom[0] zero or jal x0,0?"}
    C -- yes --> C1["Wrong or missing hex<br/>re-run stage"]
    C -- no --> D{"First FAIL line<br/>is a timeout?"}
    D -- yes --> D1["Hang: read the handshake<br/>state printed with it"]
    D -- no --> E{"Mismatch in a CHECK line?"}
    E -- yes --> E1["Compare directed vs CPU path<br/>add +VERBOSE_MMIO"]
    E -- no --> F["Only now open the waveform<br/>drop +NO_VCD for one run"]
```

## What Changed

| Before | After |
|--------|-------|
| Log header listed the stage command but did not run it | Prologue runs the stage command and fails loudly if it fails |
| A crash could end with no verdict line | Epilogue appends `[TB][RESULT] TEST FAIL` with the last fatal reason |
| Monitor sampled GPIO/UART data at AW | Monitor samples W beats by strobe lane |
| "Can you send me the waveform?" | "Paste the REPRODUCE line" |
| Waveform first | Log first, waveform for cycle ordering only |

**Figure 4: Failure-to-guard loop.**
```mermaid
flowchart LR
    F1["Failure seen"] --> F2["Classify from log<br/>first FAIL line only"]
    F2 --> F3["Root cause"]
    F3 --> F4["Add a guard<br/>fatal message, prologue check, monitor fix"]
    F4 --> F5["Re-run the exact REPRODUCE line"]
    F5 --> F6["Regress summary OVERALL"]
    F6 --> F1
```

## Repro / Checklist
From `ASIC_RTL/` of the archived tree:

```bash
# Re-run one directed test exactly as logged
make simulate-directed-only SIMULATOR=VERILATOR TESTCASE=TESTCASE_GPIO_CONTROL SIM_PLUSARGS="+NO_VCD"

# Same test with per-address MMIO trace and AXI route monitor
make simulate-directed-only TESTCASE=TESTCASE_GPIO_CONTROL SIM_PLUSARGS="+VERBOSE_MMIO +VERBOSE_AXI_MON"

# CPU test: stage the matching bootrom, then simulate
make -C ../software/testcases/simple_core_cpu_tests TEST=gpio_walk stage
make simulate-cpu-only TESTCASE=TESTCASE_ALL CPU_ONLY_CYCLES=1500000 SIM_PLUSARGS="+NO_VCD"
```

- Never delete a failing log before filing the bug; `make clean-artifacts` removes everything under `artifacts/`.
- Paste the REPRODUCE line into the bug, not a screenshot.
- Read only the first `[FAIL]` line; later failures are usually a cascade.
- The seed is metadata only on this RTL (the prologue says so). Do not chase seed sensitivity here.
- Drop `+NO_VCD` for exactly one debug run, not for the regression.

## Lessons
1. The first `[FAIL]` line plus the prologue answers most failures. Read them before opening a waveform.
2. A log header that names a step without running it is worse than no header. Make the wrapper do what it prints.
3. A monitor that samples at the wrong handshake produces false passes. Sample the W beat, using the strobes, not the AW beat.
4. Every timeout should print the handshake state it was waiting on.
5. Failed runs are assets. Each one should leave behind a guard that catches it next time.

## CTA
Take your last three failing runs. For each one, write down which log line pointed at the cause. If the answer is "none, I needed the waveform", add that line to the TB or the wrapper first.
