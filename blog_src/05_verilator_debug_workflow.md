# From Waveforms to Root Cause: A Practical Verilator Debug Workflow: My Experiences From The Past: Sweat To Register To Reality

**Category:** Simulation and Debug · **Level:** Intermediate · **Read time:** 8 min
**Related:** [23 Reproducible debug loops](23-reproducible-debug-loops.html) · [14 Lessons from failed sim runs](14-lessons-from-failed-sim-runs.html) · [20 Fast sim parameterization trade-offs](20-fast-sim-parameterization-tradeoffs.html) · [17 Regression summary signal-to-noise](17-regression-summary-signal-to-noise.html) · [04 Lane-aware MMIO helpers](04-lane-aware-mmio-helpers.html)

## Hook
The fastest waveform is the one you never dump.
On SoC64 bring-up, most failures were explained by one log line: the check name, the expected value and the actual value.
We opened GTKWave only when the question was "in what order" or "for how many cycles".

## At a Glance
- **Problem:** VCD-first debugging made each iteration slow and each artifact huge, and nobody could rerun a colleague's failure exactly.
- **Root cause:** the log did not carry enough: no reproduce command, no record of plusargs, checks that printed only "FAIL".
- **Fix:** every log starts with a `REPRODUCE` line, checks print expected vs actual, verbosity is opt-in by plusarg, and waves are off by default in loops (`+NO_VCD`, shallow trace depth).
- **Result:** a debug loop of "rerun one command, read the log, add one plusarg", with VCDs reserved for timing and ordering bugs.

## Context
This is the SoC with the simple RV64I core (now archived under `SoC64/Archive/Simple_RISCV_System`). Simulation is Verilator, driven from `ASIC_RTL/Makefile`, with logs and waves under `ASIC_Simulation/artifacts/`. On Windows the flow runs in MSYS2 MINGW64. The repo CI (`azure-pipelines.yml`) rejects anything older than Verilator 5.x, because the Makefile uses `--timing`.

There are three ways to run a test:

- `simulate-directed-only`: the testbench drives the core's AXI master port; the CPU is quiesced.
- `simulate-cpu-only`: firmware in the boot ROM runs on the core for `CPU_ONLY_CYCLES`.
- `run-cpu-only`: rerun the existing Verilator binary with a newly staged `bootrom.hex`, no rebuild.

**Figure 1: Where a simulation run lives (make target to artifact).**

```mermaid
flowchart LR
    MK["ASIC_RTL/Makefile<br/>simulate-directed-only<br/>simulate-cpu-only<br/>run-cpu-only"] --> VL["verilator --binary --timing<br/>top tb_asic_top"]
    MK --> ST["SIM_REPRO_STAGE_CMD<br/>stage bootrom.hex"]
    VL --> BIN["obj_dir/Vtb_asic_top"]
    BIN --> RUN["scripts/run_verilator_sim.sh"]
    RUN --> REC["scripts/sim_log_record.sh<br/>prologue and epilogue"]
    RUN --> LOG["artifacts/tb_asic_top_VERILATOR_TAG.log"]
    RUN --> VCD["artifacts/tb_asic_top_VERILATOR_TAG.vcd<br/>only without +NO_VCD"]
    LOG --> SUM["scripts/regress_summary.py<br/>directed_regress_summary.txt<br/>cpu_regress_summary.txt"]
```

## How It Works

### Commands (from `ASIC_RTL/`, verified against the Makefile and `BUILD_GUIDE.md`)
```bash
# One directed test, no waveform
make simulate-directed-only TESTCASE=TESTCASE_SANITY_PRECHECK SIM_PLUSARGS="+NO_VCD"

# One CPU program; most CPU tests use TESTCASE_ALL, the log tag names the program
make simulate-cpu-only TESTCASE=TESTCASE_ALL SIM_LOG_TAG=CPU_ONLY_gpio_walk \
  CPU_ONLY_CYCLES=2000000 SIM_PLUSARGS="+NO_VCD"

# Same binary, new firmware: no Verilator rebuild
make run-cpu-only TESTCASE=TESTCASE_ALL SIM_LOG_TAG=CPU_ONLY_gpio_walk SIM_PLUSARGS="+NO_VCD"

# Regression bundles
make directed-regress SIMULATOR=VERILATOR SIM_PLUSARGS="+NO_VCD"
make cpu-regress-fast SIMULATOR=VERILATOR SIM_PLUSARGS="+NO_VCD"
```
`cpu-regress` stages each program, then rebuilds Verilator only when the `TESTCASE` define changes. Otherwise it calls `run-cpu-only`. `BUILD_GUIDE.md` puts the saving at about 60–90 s per avoided rebuild.

### Makefile knobs that matter

| Variable | Default | Purpose |
|---|---|---|
| `VERILATOR_TRACE_DEPTH` | 4 | Shallow trace hierarchy, small VCDs |
| `VERILATOR_TRACE_MAX_ARRAY` | 64 | Cap array dumping |
| `VERILATOR_TRACE_MAX_WIDTH` | 512 | Cap wide-signal tracing |
| `VERILATOR_CFLAGS` | `-D_GLIBCXX_USE_CXX11_ABI=0` on MinGW, empty elsewhere | libstdc++ ABI for MSYS2/MinGW |
| `VERILATOR_MAKEFLAGS` | `OPT_GLOBAL=-O0 OPT_FAST=-O0` on MinGW, empty elsewhere | Avoid silent MinGW g++ failures compiling the Verilator runtime |
| `CPU_ONLY_CYCLES` | 20000 | Cycle budget for one CPU run |
| `CPU_REGRESS_CYCLES` / `_FAST` | 7000000 / 1500000 | Cycle budget per regress program |
| `COVERAGE` | 0 | `1` adds Verilator `--coverage` |

The Makefile detects MinGW from the compiler triplet (`cc -dumpmachine`), not from `$(OS)`, because `OS` is often unset when make starts from PowerShell or cmd.

### Plusargs (listed in every log by `sim_log_record.sh`)

| Plusarg | Effect |
|---|---|
| `+NO_VCD` | Skip the waveform file |
| `+VCD_DUMP_DEPTH=N` | Wave depth under the DUT (0 = all) |
| `+VERBOSE_MMIO` | `[TB][MMIO] WRITE/READ` per address, with data and strobe |
| `+QUIET_CHECKS` | Suppress `[TB][CHECK]` expected-vs-actual lines |
| `+VERBOSE_CPU_MMIO` | Per-access CPU GPIO/UART trace (CPU-only) |
| `+VERBOSE_AXI_MON` | `[AXI-ROUTE-AW/AR]` on core transactions |
| `+VERBOSE_PC_TRACE` | `[CPU-PC-TRACE]` control flow (`+PC_TRACE_MAX=N`) |
| `+VERBOSE_UART_MON` | UART TX edge monitor |

### The log contract
`run_verilator_sim.sh` wraps the binary: it calls `sim_log_record.sh prologue`, appends the simulator output, then calls `epilogue` with the exit code. The prologue writes the simulator, run mode, `TESTCASE` define, log tag, boot ROM path, plusargs and a `REPRODUCE from ASIC_RTL/` line. If a boot ROM stage command is set, the prologue actually runs it and logs the result. The epilogue adds `[TB][RESULT] TEST PASS` or `TEST FAIL` if the testbench did not, and on failure copies the last `%Fatal` or `[FAIL]` line into the result banner.

A real header from `tb_asic_top_VERILATOR_DIRECTED_ONLY_SANITY_PRECHECK.log` (path shortened):
```text
[SIM-LOG] Run mode: directed-only
[SIM-LOG] TESTCASE (Verilator define): TESTCASE_SANITY_PRECHECK
[SIM-LOG] SIM_PLUSARGS: +DIRECTED_ONLY +NO_VCD
[SIM-LOG] REPRODUCE from ASIC_RTL/:
[SIM-LOG]   cd .../ASIC_RTL && make simulate-directed-only SIMULATOR=VERILATOR TESTCASE=TESTCASE_SANITY_PRECHECK SIM_LOG_TAG=DIRECTED_ONLY_SANITY_PRECHECK SIM_PLUSARGS="+DIRECTED_ONLY +NO_VCD"
...
[TB][CHECK] Sanity GPIO pattern 1 IN: expected=0x00000000000000a5 actual=0x00000000000000a5 PASS
```
Fatal checks such as `tb_check_u64_fatal` print `[FAIL] <name> exp=0x... got=0x...` and stop the run.

**Figure 2: What one run writes, in order.**

```mermaid
sequenceDiagram
    participant U as Engineer
    participant MK as make target
    participant RS as run_verilator_sim.sh
    participant REC as sim_log_record.sh
    participant SIM as Vtb_asic_top
    participant LOG as artifacts log
    U->>MK: make simulate-directed-only TESTCASE=... SIM_PLUSARGS=+NO_VCD
    MK->>RS: --log --mode --testcase --plusargs -- binary
    RS->>REC: prologue
    REC->>LOG: header, plusargs, REPRODUCE line
    RS->>SIM: run with plusargs
    SIM->>LOG: TB CHECK lines, FAIL lines, MMIO trace if enabled
    SIM-->>RS: exit code
    RS->>REC: epilogue with exit code
    REC->>LOG: TB RESULT banner, REPRODUCE again, verbosity help
```

## Failure / Debug Story
Two kinds of failure taught us the loop.

**Compile-time.** Bringing PULP `riscv-dbg` into the build failed first on missing modules. Verilator's missing-module error lists every directory it searched. We treated that list as the vendoring checklist and pulled in exactly what was missing instead of guessing. What ended up vendored is visible in the repo: `IP/riscv_dbg/debug_rom/debug_rom.sv`, the `src/dm_*.sv` and `dmi_*.sv` files, two tech-cell stubs (`stubs/tc_clk_inverter.sv`, `stubs/tc_clk_mux2.sv`), and `common_cells` (including `fifo_v3.sv`) under `IP/common_cells`. Lint warnings from the vendored code were noted but not chased until functional tests passed.

**Run-time.** For CSR bring-up, the first move was never the waveform. Rerun the `REPRODUCE` line with `+VERBOSE_MMIO`, then grep the log for the register. If the write shows the wrong strobe, it is a testbench lane problem (see article 04). If the write is right and the read is wrong, it is RTL or the bridge. Only then open the VCD, at a known time, on a known handful of signals.

A third class was self-inflicted: stale firmware. The log header used to mention the boot ROM stage step without running it, so a CPU-only run could check a GPIO testbench against a UART boot image. The prologue now executes the stage command and logs its output, and the Makefile picks the right stage command for the slot-matrix tests.

**Figure 3: The debug decision tree, log first.**

```mermaid
flowchart TD
    A["Test failed"] --> B["Copy REPRODUCE line from the log header"]
    B --> C{"Compile error?"}
    C -->|"Yes"| D["Read the search-path list in the error<br/>vendor the missing file or stub"]
    C -->|"No"| E{"FAIL line has exp and got?"}
    E -->|"Yes"| F["Rerun with +VERBOSE_MMIO<br/>grep the register address"]
    E -->|"No, timeout or hang"| G["Rerun with +VERBOSE_AXI_MON<br/>or +VERBOSE_PC_TRACE"]
    F --> H{"Write strobe and data correct?"}
    H -->|"No"| I["Testbench or firmware lane bug"]
    H -->|"Yes"| J{"Ordering or cycle-count question?"}
    G --> J
    J -->|"No"| K["RTL or bridge: read the decode logic"]
    J -->|"Yes"| L["Drop +NO_VCD, dump with VCD_DUMP_DEPTH<br/>open the wave at the logged time"]
```

## What Changed

| Area | Before | After |
|---|---|---|
| Reproduce | "What did you run?" in chat | `REPRODUCE from ASIC_RTL/` line in every log header and footer |
| Waves | On by default, deep | `+NO_VCD` in loops and regressions; `VERILATOR_TRACE_DEPTH=4` when on |
| Checks | Pass/fail only | `[TB][CHECK] expected=... actual=...`; fatal checks print `exp=` and `got=` |
| Verbosity | Edit the testbench | Opt-in plusargs, listed in the log footer |
| Firmware rerun | Full Verilator rebuild | `run-cpu-only` on the same binary |
| Result | Grep for anything red | `[TB][RESULT]` banner from the epilogue; summary text files per regress |
| Windows | Make from any shell | MSYS2 MINGW64; MinGW detected by compiler triplet |

**Figure 4: The loop, before and after.**

```mermaid
flowchart LR
    subgraph BEFORE["Before"]
        B1["Rebuild with full trace"] --> B2["Dump large VCD"]
        B2 --> B3["Search the waveform"]
        B3 --> B4["Edit testbench to print more"]
        B4 --> B1
    end
    subgraph AFTER["After"]
        A1["Copy REPRODUCE line"] --> A2["Run with +NO_VCD"]
        A2 --> A3["Read CHECK and FAIL lines"]
        A3 --> A4["Add one verbosity plusarg"]
        A4 --> A5{"Timing question?"}
        A5 -->|"No"| A2
        A5 -->|"Yes"| A6["One targeted VCD"]
    end
```

## Repro / Checklist
From `SoC64/Archive/Simple_RISCV_System/ASIC_RTL`, in MSYS2 MINGW64 after `source ../TOOL_Installation/setup.sh`:
```bash
make simulate-directed-only TESTCASE=TESTCASE_SANITY_PRECHECK SIM_PLUSARGS="+NO_VCD"
head -20 ../ASIC_Simulation/artifacts/tb_asic_top_VERILATOR_DIRECTED_ONLY_SANITY_PRECHECK.log
make regress-summary-directed   # re-parse logs if a regress was interrupted
```
- [ ] Pass `SIM_PLUSARGS="+NO_VCD"` in every printf-style loop and every regression.
- [ ] Keep `VERILATOR_TRACE_DEPTH=4` unless you need a deeper hierarchy; raise it for one run, not for the default.
- [ ] Every check prints name, expected and actual, in hex.
- [ ] Every log starts with a command that reproduces it.
- [ ] Use `run-cpu-only` when only firmware changed.
- [ ] On Windows, run make from MSYS2 MINGW64. In PowerShell, `&&` does not chain (use `;`), and a different host `g++` can break the Verilator C++ step with little diagnostic text.
- [ ] After a missing-module compile error, read the searched-paths list before vendoring anything.

## Lessons
1. Optimise for time to the first actionable log line, not time to the first pixel in a wave viewer.
2. A log that does not contain its own reproduce command is a screenshot, not evidence.
3. Expected vs actual in hex, with a check name, solves most CSR failures without waves.
4. Verbosity belongs in plusargs, so you can raise it without a rebuild and the log says what was on.
5. Waves answer "when" and "in what order". Logs answer "what". Use each for its question.
6. Separate rebuild from rerun. Firmware-only changes should never wait for Verilator.
7. Pin the toolchain environment (shell, compiler, Verilator major version). Most "Verilator is flaky" reports were environment mismatches.

## CTA
Take your last failing test. Without opening a waveform, can you rerun it with one command and explain the failure from the log alone? If not, add a reproduce line and expected-vs-actual checks before you add more tests.
