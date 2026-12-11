# Fast Sim Parameterization: Trading Cycles for Confidence: My Experiences From The Past: Sweat To Register To Reality

**Category:** Simulation Performance / Regression Policy · **Level:** Intermediate · **Read time:** 9 min
**Related:** [05 Verilator debug workflow](05-verilator-debug-workflow.html) · [16 IP TB to SoC regression](16-ip-tb-to-soc-regression-bridge.html) · [17 Regression summary](17-regression-summary-signal-to-noise.html) · [24 CI for hardware regressions](24-ci-for-hardware-regressions.html) · 107 LPDDR5 128 MiB behavioural DRAM

## Hook
Our CPU regression ran every firmware test for 7,000,000 cycles. The fast variant ran 5 tests for 1,500,000 cycles. We put the fast one in PR CI on 27 May 2026 and replaced it with the full run the next day.
The knob was never the problem. Not writing down what the knob skips was.

## At a Glance
- **Problem:** a full Verilator SoC regression is slow, so people want a fast variant. Fast variants quietly drop tests, cycles and hardware size.
- **Root cause:** the speed knobs live in several places (Makefile variables, compile defines, plusargs) and each one removes a different kind of coverage.
- **Fix:** every knob is a named Makefile variable or define with a comment, the regress loop rebuilds only when it must, and the fast/full split is a written CI policy.
- **Result:** fast runs are for local iteration and coverage collection; merges are gated by the full test list. The xAI engine runs in a deliberately shrunken shape, and the golden model is written for that shape.

## Context
This is the archived SoC64-M tree (`asic_top`, archived 23 Sep 2026). Simulation is Verilator 5 with `--timing`, driven by `ASIC_RTL/Makefile`. The same ideas carried into the current CVA6-based tree as `mini-regress` and `full-regress`.

**Figure 1: Where each speed knob acts.**
```mermaid
flowchart LR
    subgraph COMPILE["Compile time (rebuild needed)"]
        K1["LPDDR5_SIZE_MB<br/>default 128"]
        K2["XAI_AI_FAST_SIM<br/>array 2x2x8"]
        K3["VERILATOR_TRACE_DEPTH<br/>default 4"]
        K4["TESTCASE define"]
    end
    subgraph RUN["Run time (no rebuild)"]
        R1["CPU_ONLY_CYCLES<br/>CPU_REGRESS_CYCLES"]
        R2["+NO_VCD<br/>+VCD_DUMP_DEPTH"]
        R3["bootrom.hex<br/>staged per test"]
    end
    subgraph LIST["Selection"]
        S1["CPU_REGRESS_TESTS<br/>auto-discovered"]
        S2["CPU_REGRESS_TESTS_FAST<br/>5 tests"]
    end
    COMPILE --> BIN["Vtb_asic_top binary"]
    RUN --> SIM["One simulation"]
    BIN --> SIM
    LIST --> LOOP["cpu-regress loop"]
    LOOP --> SIM
```

## How It Works
The Makefile defaults (`ASIC_RTL/Makefile`):

| Variable | Default | Used by |
|----------|---------|---------|
| `CPU_ONLY_CYCLES` | 20,000 | single `simulate-cpu-only` run |
| `CPU_REGRESS_CYCLES` | 7,000,000 | `cpu-regress` (all `test_*.c` except xAI, auto-discovered) |
| `CPU_REGRESS_TESTS_FAST` | `gpio_walk sanity_precheck uart_hello lpddr5_behav dma_memcpy` | `cpu-regress-fast` |
| `CPU_REGRESS_CYCLES_FAST` | 1,500,000 | `cpu-regress-fast` |
| `xai-cpu-regress` cycles | 20,000,000 | xAI firmware tests |
| `LPDDR5_SIZE_MB` | unset, so `soc_memory_cfg.svh` gives 128 | behavioural DRAM size |
| `VERILATOR_TRACE_DEPTH` | 4 | VCD hierarchy depth |
| `SIM_PLUSARGS` in regress | `+NO_VCD` | no waveform file |

The fast target is one line:

```makefile
cpu-regress-fast:
	$(MAKE) cpu-regress CPU_REGRESS_TESTS="$(CPU_REGRESS_TESTS_FAST)" CPU_REGRESS_CYCLES=$(CPU_REGRESS_CYCLES_FAST) SIM_PLUSARGS="+NO_VCD"
```

The regress loop avoids most rebuilds. For each CPU test it stages the firmware into `bootrom.hex`, works out the `TESTCASE` define, and only runs Verilator again when that define changes. Otherwise it calls `run-cpu-only`, which reuses `work/obj_dir/Vtb_asic_top` with the new bootrom.

**Figure 2: The cpu-regress loop.**
```mermaid
flowchart TD
    A["Next test t"] --> B["make stage TEST=t<br/>copies hex to ASIC_RTL/bootrom.hex"]
    B --> C{"TESTCASE for t<br/>same as last?"}
    C -- no --> D["clean-work, then simulate-cpu-only<br/>Verilator rebuild"]
    C -- yes --> E["run-cpu-only<br/>reuse binary, new bootrom"]
    D --> F["Log: tb_asic_top_VERILATOR_CPU_ONLY_t.log"]
    E --> F
    F --> G{"More tests?"}
    G -- yes --> A
    G -- no --> H["regress-summary-cpu"]
```

Two knobs need care because their names suggest something else:

- **`XAI_AI_FAST_SIM`** does not speed up a clock. In `asic_top.v` it overrides the AI engine to `NUM_CLUSTERS=2`, `CORES_PER_CLUSTER=2`, `MACS_PER_CORE=8`, `AI_FIFO_DEPTH=8`. The IP default is 8 x 8 x 2048 MACs with depth 16. `XAI_VISION=1` always adds it.
- **`OPT_GLOBAL=-O0`** is not a speed setting. The Makefile forces it only on MSYS2/MinGW, because MinGW g++ "can fail silently compiling Verilator's runtime with -Os + -fcoroutines".

## Failure / Debug Story
The CI history in `azure-pipelines.yml` is the clearest record of the trade-off:

- **27 May 2026:** the first pipeline ran `directed-regress` plus `cpu-regress-fast` on every PR and the full `cpu-regress` nightly.
- **28 May 2026:** "run full cpu-regress in PR/CI instead of fast smoke subset", so that "CPU coverage aligns with full regression expectations". The fast subset moved to the optional coverage job (`cpu-regress-fast` with `COVERAGE=1`).
- **17 Jun 2026 onwards:** the CVA6-based tree took over CI with the same split under new names: `mini-regress` (minimal SoC profile) on PRs and `full-regress` with `XAI_VISION=1` on a schedule every second day.

What the fast subset skipped is easy to list once you look. Of the 19 non-xAI CPU tests, 14 are not in the fast list, including both IRQ tests (`clint_timer_irq`, `uart_irq`), the DMA rule tests (`dma_region_limit`, `dma_dram_enable_gate`), `lpddr5_dma_pipeline` and all three AXI/AHB slot-matrix tests.

The xAI shape has a subtler cost. `tb_xai_golden_accum_4words` hardcodes `macs_per_core = 8` and the core order 0, 2, 1, 3 of a 2 x 2 array. The SoC golden test is correct only for the fast-sim shape. That is fine as long as everyone knows that the full-size engine is never simulated at SoC level.

**Figure 3: What a fast run cannot tell you.**
```mermaid
flowchart TD
    F["cpu-regress-fast passed"] --> Q1{"Feature tested by one of<br/>the 5 fast tests?"}
    Q1 -- no --> N1["No evidence:<br/>IRQ, DMA rules, slot matrix, peripheral mix"]
    Q1 -- yes --> Q2{"Finishes inside<br/>1.5M cycles?"}
    Q2 -- no --> N2["Ends without a marker:<br/>UNKNOWN, see article 17"]
    Q2 -- yes --> Q3{"Depends on array size<br/>or DRAM size?"}
    Q3 -- yes --> N3["Only the shrunken shape<br/>or default 128 MiB was run"]
    Q3 -- no --> OK["Fast result is real evidence"]
```

## What Changed

| Gate | Archived tree, 27 May | Archived tree, from 28 May | Current tree |
|------|-----------------------|----------------------------|--------------|
| PR | `directed-regress` + `cpu-regress-fast` | `directed-regress` + full `cpu-regress` | `mini-regress` (minimal profile) |
| Scheduled | full `cpu-regress` daily at 02:00 | same | `full-regress`, `XAI_VISION=1`, every 2nd day at 03:00 |
| Fast subset used for | PR gate | coverage collection only | local iteration |
| xAI engine size | 2 x 2 x 8 (fast-sim) | same | same define in `soc/Makefile` |

**Figure 4: Choosing a gate.**
```mermaid
flowchart LR
    A["Edit firmware only"] --> A1["run-cpu-only<br/>no rebuild"]
    B["Edit one RTL block"] --> B1["One directed test<br/>plus cpu-regress-fast locally"]
    C["Open a PR"] --> C1["Full test list<br/>reduced cycles only where documented"]
    D["Schedule"] --> D1["Full list, full profile,<br/>XAI_VISION=1"]
    E["Release"] --> E1["All of the above,<br/>summaries archived"]
```

## Repro / Checklist
From `ASIC_RTL/` of the archived tree:

```bash
make cpu-regress-fast                         # 5 tests, 1.5M cycles, +NO_VCD
make cpu-regress                              # all non-xAI CPU tests, 7M cycles
make cpu-regress CPU_REGRESS_TESTS="uart_irq clint_timer_irq"   # targeted full-cycle run
make compile LPDDR5_SIZE_MB=8                 # smaller behavioural DRAM for local runs
make run-cpu-only TESTCASE=TESTCASE_ALL CPU_ONLY_CYCLES=1500000 SIM_PLUSARGS="+NO_VCD"
```

- Write next to every `*_FAST` list which tests it drops and why that is acceptable.
- Never cut cycles on the only test that covers a feature.
- Give knobs honest names, or comment them: "fast sim" here means "smaller array".
- If a golden model depends on a fast-sim shape, say so in the golden model.
- Check the Verilator walltime line at the end of each log (`walltime ... s`); slower sims are a regression too.
- Use `run-cpu-only` after firmware-only edits; it needs an existing `work/obj_dir/Vtb_asic_top`.

## Lessons
1. A fast regression is a different test plan. Treat its list and cycle budget as reviewed policy, not a Makefile detail.
2. We moved the fast subset out of the PR gate after one day. Speed helps people iterate; it should not decide merges.
3. Name knobs for what they do. `XAI_AI_FAST_SIM` shrinks the hardware; `-O0` on MinGW avoids a toolchain failure.
4. Rebuild only when the compiled design changes. Staging a new bootrom into an existing binary is the cheapest speed-up we had.
5. Shrunken hardware shapes leak into golden models. Document the dependency where the model lives.

## CTA
Take your fast regression target and write one line per omitted test: why it is safe to skip on this gate. If you cannot write the line, the test belongs back in the gate.
