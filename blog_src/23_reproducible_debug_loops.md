# Reproducible Debug Loops: One Command to Failure: My Experiences From The Past: Sweat To Register To Reality

**Category:** Verification Infrastructure / Debug · **Level:** Intermediate · **Read time:** 9 min
**Related:** [05 Verilator debug workflow](05-verilator-debug-workflow.html) · [14 Lessons from failed sim runs](14-lessons-from-failed-sim-runs.html) · [17 Regression summary](17-regression-summary-signal-to-noise.html) · [20 Fast-sim parameterization](20-fast-sim-parameterization-tradeoffs.html) · [24 CI for hardware regressions](24-ci-for-hardware-regressions.html) · 64 Stage bootrom for CPU Verilator

## Hook
"I can't reproduce it" usually means "I don't know exactly what you ran". So we made every simulation log say exactly what was run, at the top and at the bottom, as one line you can paste.
Then we moved the tree to an archive folder, and every REPRODUCE line in the old logs pointed at a directory that no longer existed. Reproducibility has a shelf life too.

## At a Glance
- **Problem:** a failing run is only useful if someone else can rerun it bit-for-bit: same testcase define, same firmware image, same plusargs, same cycle budget.
- **Root cause:** those inputs were spread across Makefile defaults, environment, staged files and the shell history of whoever ran it.
- **Fix:** `run_verilator_sim.sh` + `sim_log_record.sh` write a prologue and epilogue into every log with the run's identity and a `[SIM-LOG] REPRODUCE` line; the prologue also runs the bootrom stage step it prints.
- **Result:** the debug loop is "copy line, add one plusarg, rerun, fix, rerun the same line, re-summarize". What still breaks it: absolute paths baked into the line.

## Context
This is the archived SoC64-M tree (`asic_top`, archived 23 Sep 2026); the current CVA6-based tree inherited the same scripts and extended them. All simulations are Verilator 5 runs started from `ASIC_RTL/Makefile`.

**Figure 1: What goes into one reproducible run.**
```mermaid
flowchart LR
    TC["TESTCASE define<br/>compile time"] --> BIN["work/obj_dir/Vtb_asic_top"]
    SRC["RTL and TB sources"] --> BIN
    FW["software/testcases/.../test_t.c"] -->|"make stage TEST=t"| HEX["ASIC_RTL/bootrom.hex"]
    PA["SIM_PLUSARGS<br/>+NO_VCD, +VERBOSE_MMIO"] --> RUN["Simulation"]
    CY["CPU_ONLY_CYCLES"] --> RUN
    BIN --> RUN
    HEX --> RUN
    RUN --> LOG["Log with prologue,<br/>REPRODUCE, epilogue"]
    TC -.-> LOG
    HEX -.-> LOG
    PA -.-> LOG
    CY -.-> LOG
```

## How It Works
The Makefile hands every input to the wrapper (`ASIC_RTL/Makefile`, `simulate` target, abridged):

```makefile
cd $(WORK_DIR)/obj_dir && bash "$(RUN_VERILATOR_SIM)" \
    --log "$(SIM_LOG_FILE)" --simulator "$(SIMULATOR)" --mode "$(SIM_RUN_MODE)" \
    --seed "$(SIM_SEED)" --repro-target "$(SIM_REPRO_TARGET)" \
    --testcase "$(TESTCASE)" --log-tag "$(SIM_LOG_TAG)" \
    --bootrom "$(BOOTROM_HEX)" --cycles "$(CPU_ONLY_CYCLES)" \
    --plusargs "$(SIM_RUN_PLUSARGS)" --stage-cmd "$(SIM_REPRO_STAGE_CMD)" \
    --asic-rtl-dir "$(CURDIR)" -- \
    $(VERILATOR_SIM_BIN) +VCD_FILE=$(SIM_VCD_FILE) +BOOTROM_HEX=$(BOOTROM_HEX) $(SIM_RUN_PLUSARGS)
```

`sim_log_record.sh` builds the reproduce command from those values:

```bash
repro_make() {
  local extra=""
  if [[ "$repro_target" == "simulate-cpu-only" || "$repro_target" == "run-cpu-only" ]]; then
    extra=" CPU_ONLY_CYCLES=${cycles}"
  fi
  printf 'make %s SIMULATOR=%s TESTCASE=%s SIM_LOG_TAG=%s%s SIM_PLUSARGS="%s"' \
    "$repro_target" "$simulator" "$testcase" "$log_tag" "$extra" "$plusargs"
}
```

| Prologue field | Why it is there |
|----------------|-----------------|
| `Simulator`, `Run mode` | directed-only, cpu-only, sdk-debug |
| `Seed (run metadata)` | log correlation only; the prologue says "RTL is deterministic" |
| `TESTCASE (Verilator define)` | the compiled-in testcase selection |
| `SIM_LOG_TAG` | log and VCD file names |
| `BOOTROM_HEX` | absolute path of the image actually loaded |
| `CPU_ONLY_CYCLES` | cpu-only runs: the cycle budget |
| `SIM_PLUSARGS` | the run-time switches, including `+DIRECTED_ONLY` / `+CPU_ONLY` |
| `Pre-step (stage bootrom)` | the firmware staging command, which the prologue then executes |
| `REPRODUCE from ASIC_RTL/` | `cd <dir> && make <target> ...` |

The epilogue repeats REPRODUCE after the exit code and prints the verbosity menu (`+VERBOSE_MMIO`, `+VERBOSE_AXI_MON`, `+VERBOSE_PC_TRACE`, `+VERBOSE_UART_MON`, `+VCD_DUMP_DEPTH=<N>`, `+NO_VCD`, `+QUIET_CHECKS`), so the next step is printed right under the failure.

The targets are written to accept their own logged arguments. `simulate-directed-only` builds `+DIRECTED_ONLY $(filter-out +DIRECTED_ONLY,$(SIM_PLUSARGS))`, so feeding the logged `SIM_PLUSARGS="+DIRECTED_ONLY +NO_VCD"` back in does not duplicate the mode switch.

**Figure 2: The debug loop.**
```mermaid
flowchart TD
    A["Failing log"] --> B["Copy REPRODUCE line"]
    B --> C["Add one verbosity plusarg<br/>or drop +NO_VCD"]
    C --> D["Rerun: same define, same image"]
    D --> E["Fix RTL, TB or firmware"]
    E --> F["Rerun the original line unchanged"]
    F --> G{"Passes?"}
    G -- no --> C
    G -- yes --> H["make regress-summary-cpu or -directed"]
    H --> I["OVERALL PASS"]
```

Rerunning without rebuilding is a separate target. `run-cpu-only` reuses `work/obj_dir/Vtb_asic_top` and stops with `[ERROR] Missing ... — run make simulate-cpu-only TESTCASE=... first` if the binary is absent. It still runs the stage command first, so the image matches the test.

## Failure / Debug Story
**A header that described a step instead of doing it.** `sim_log_record.sh` carries the history in a comment: the log header "used to mention staging but did not run it — stale bootrom.hex then breaks CPU-only checks (e.g. TESTCASE_AXI_AHB_SLOT_MATRIX_GPIO vs UART image)". A reproduce line is only as good as the state it assumes. The fix was to execute the stage command inside the prologue and stop the run with `[SIM-LOG] ERROR: bootrom stage command failed` if it fails.

**Paths that depend on where you stand.** The Makefile resolves everything it passes to the wrapper with `abspath`: artifact directory, bootrom, scripts, the CPU test directory. Even test discovery moved to Python because `$(shell ls|sed)` mangled Windows paths (the Makefile comment cites `\t` and `\b`).

**Paths that depend on where the tree lives.** The REPRODUCE line starts with `cd $(CURDIR)`, an absolute path. The archived SANITY_PRECHECK log in the repo says `cd /mnt/d/d_source_code/soc-platform/SoC64/Simple_RISCV_System/ASIC_RTL && make ...`. That is a WSL path on one machine, and since 23 Sep 2026 the tree lives under `SoC64/Archive/`. The line is still a perfect description of what ran; it is no longer a command anyone can paste.

**Figure 3: Where a REPRODUCE line goes stale.**
```mermaid
flowchart TD
    R["REPRODUCE line in an old log"] --> Q1{"Same machine and mount?"}
    Q1 -- no --> X1["cd path fails: /mnt/d vs D: vs CI agent"]
    Q1 -- yes --> Q2{"Tree still at that path?"}
    Q2 -- no --> X2["cd path fails after archive move"]
    Q2 -- yes --> Q3{"Stage step still runs?"}
    Q3 -- no --> X3["Stale bootrom: wrong image"]
    Q3 -- yes --> Q4{"Same tool version?"}
    Q4 -- no --> X4["Different elaboration or timing"]
    Q4 -- yes --> OK["Bit-exact rerun"]
```

## What Changed

| Item | Archived tree | Current tree |
|------|---------------|--------------|
| REPRODUCE target | `simulate-*` or `run-cpu-only` | adds `run-directed-only` (rerun without rebuild) |
| Seed | metadata, not in REPRODUCE | `SIM_SEED=<n>` included in REPRODUCE |
| Build profile | n/a | `SOC64_MINIMAL_SOC=<0/1>` logged and included |
| Binary command line | not logged | `[SIM-LOG] Verilator command line:` logged |
| Stage step | executed by the prologue | same |
| Paths | absolute `cd` | still absolute (`cd .../soc && make -C .../soc ...`) |
| Batch rerun | regress targets | `scripts/run_failing_subset.sh` reruns a named set |

One small sign of accumulated plumbing in the current logs: `SIM_PLUSARGS: +DIRECTED_ONLY +DIRECTED_TEST=GPIO_CONTROL +NO_VCD +NO_VCD`. The same switch arrives twice through the layers of make variables. Harmless here, but a reminder to normalize arguments before logging them.

**Figure 4: Log sections and who writes them.**
```mermaid
sequenceDiagram
    participant MK as make target
    participant W as run_verilator_sim.sh
    participant R as sim_log_record.sh
    participant V as Verilator binary
    MK->>W: all run inputs as options
    W->>R: prologue
    R->>R: write identity and REPRODUCE
    R->>R: execute stage command, abort on failure
    W->>V: run with plusargs, append output
    V-->>W: exit code
    W->>R: epilogue with exit code
    R->>R: ensure a RESULT line, repeat REPRODUCE, print verbosity menu
```

## Repro / Checklist
From `ASIC_RTL/` of the archived tree:

```bash
# Directed: rerun exactly, then with MMIO trace
make simulate-directed-only SIMULATOR=VERILATOR TESTCASE=TESTCASE_GPIO_CONTROL SIM_LOG_TAG=DIRECTED_ONLY_GPIO_CONTROL SIM_PLUSARGS="+DIRECTED_ONLY +NO_VCD"
make simulate-directed-only TESTCASE=TESTCASE_GPIO_CONTROL SIM_PLUSARGS="+VERBOSE_MMIO"

# CPU: rebuild once, then iterate on firmware without rebuilding
make -C ../software/testcases/simple_core_cpu_tests TEST=gpio_walk stage
make simulate-cpu-only TESTCASE=TESTCASE_ALL CPU_ONLY_CYCLES=1500000 SIM_PLUSARGS="+NO_VCD"
make run-cpu-only TESTCASE=TESTCASE_ALL CPU_ONLY_CYCLES=1500000 SIM_PLUSARGS="+NO_VCD +VERBOSE_CPU_MMIO"
```

- Share the REPRODUCE line, not a screenshot.
- When pasting an old line, replace the `cd` path first; everything after `make` is portable.
- Copy the failing log into the bug before `make clean-artifacts`; that target empties `artifacts/`.
- CI calls the same make targets as developers; there is no CI-only simulation command.
- Check the tool version line (`Verilator 5.x ...` at the end of the log) when a rerun differs.

## Lessons
1. Reproducibility is a property of the infrastructure, not of the bug. If the wrapper does not write the command, nobody will.
2. A log must not describe a step it did not perform. Print it and run it, or do not print it.
3. Log the inputs that change behaviour: testcase define, image, plusargs, cycles, profile. Log the seed only if the design uses it, and say so.
4. Make every target accept its own logged arguments without side effects.
5. Absolute paths make a log precise and a command fragile. Log both, or log the command relative to the repo root.

## CTA
Open your newest failing log and look for a single line that reruns it. If there is none, add one to the wrapper this week. If there is one, try it from a fresh clone on another machine.
