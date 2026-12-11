# From Sweat to Register to Reality: A Product-Grade Validation Story: My Experiences From The Past: Sweat To Register To Reality

**Category:** Validation Strategy · **Level:** Intermediate · **Read time:** 10 min
**Related:** [01 SoC bring-up directed tests](01-soc-bringup-directed-tests.html) · [03 False PASS lessons](03-false-pass-testbench-lessons.html) · [17 Regression summary signal to noise](17-regression-summary-signal-to-noise.html) · [21 CSR smoke to E2E golden](21-csr-smoke-to-e2e-golden.html) · [23 Reproducible debug loops](23-reproducible-debug-loops.html) · [24 CI for hardware regressions](24-ci-for-hardware-regressions.html) · [25 OPEN_TASKS discipline](25-deferred-work-open-tasks-discipline.html) · [28 Integration-ready IP](28-integration-ready-ip-definition.html) · [29 Force to real paths](29-force-hook-to-real-path-migration.html)

## Hook
This part of the series closes not because bring-up is finished, but because we can now say what "product-grade" means for this SoC, point at the file that enforces each part, and list what it does not cover yet.
None of it is clever. It is a stack of small rules that make a regression hard to fool.

## At a Glance
- **Problem:** early runs "passed" because a log ended quietly, a test forced the signal it was meant to check, or a laptop had an RTL file CI did not.
- **Root cause:** no shared definition of evidence. Pass, fail and "no result" looked the same to a script.
- **Fix:** four pillars: layered evidence, honest contracts, reproducible infrastructure, realistic stimulus paths. Each one is a script, a Makefile target or a tracked doc.
- **Result:** on the SoC64-M tree, 18 directed tests, 19 CPU tests and 13 xAI tests run through make targets whose summary says `OVERALL: FAIL` unless every log has a PASS marker.

## Context
Most of this series came from SoC64-M, a simple RV64I SoC (tree archived 23 Sep 2026 under `SoC64/Archive/Simple_RISCV_System`). The same methods now run on the CVA6-based SoC64-A tree, which carries 82 directed `.svh` tests (13 of them xAI).

**Figure 1: The validation stack on SoC64-M.**
```mermaid
flowchart TB
    subgraph L4["Accelerator"]
        X1["xAI CSR smoke, golden CNN, vision to AI E2E<br/>13 tc_xai_* tests"]
    end
    subgraph L3["Memory and DMA"]
        D1["tc_lpddr5_behav, tc_dma_memcpy<br/>tc_dma_dram_enable_gate, tc_lpddr5_dma_pipeline"]
    end
    subgraph L2["Peripherals"]
        P1["tc_gpio_control (10 iterations)<br/>tc_uart_loopback, tc_clint_timer, tc_interrupt_routing"]
    end
    subgraph L1["Bus fabric"]
        B1["tc_axi_ahb_slot_matrix (+_gpio, +_uart)<br/>tc_ahb_uart_gpio_slots"]
    end
    subgraph L0["Gate zero"]
        S0["tc_sanity_precheck, tc_boot_rom_read"]
    end
    L0 --> L1 --> L2 --> L3 --> L4
```

## How It Works

### Pillar 1: Layered evidence
| Layer | Directed (TB drives the core port) | CPU (firmware on the core) |
|-------|------------------------------------|----------------------------|
| Bus | slot matrix, AHB UART/GPIO slots | `ahb_uart_gpio_slots` CPU image |
| Peripheral | GPIO 10 iterations, UART loopback | `gpio_walk`, `uart_hello` |
| DRAM / DMA | enable-gate negative test, DMA pipeline | `lpddr5_behav`, `dma_memcpy` |
| Accelerator | 13 xAI tests | `xai-cpu-regress` mirror, 20M cycles |
| Debug (FPGA) | BSCANE2 to AXI debug pipe with OpenOCD (`genesys2_bscan.cfg`) | RAM load template |

The CVA6 tree adds the PULP `riscv-dbg` debug module (`corev_apu/riscv-dbg`). On SoC64-M the `riscv_dbg` OpenOCD config is a template only; it is not in the synthesized netlist.

### Pillar 2: Honest contracts
Every testcase ends with one of two lines from `tb_helpers.sv`:

```systemverilog
$display("[TB][RESULT] TEST PASS: %s", test_name);
$display("[TB][RESULT] TEST FAIL: %s: %s", test_name, reason);
```

`scripts/regress_summary.py` classifies each log as PASS, FAIL or UNKNOWN, and treats UNKNOWN as failure:

```python
overall = "PASS" if n_fail == 0 and n_unk == 0 and n_pass > 0 else "FAIL"
```

`OPEN_TASKS.md` is the "single source of truth for pending work", and `INTEGRATION.md` keeps numbered open items (P1–P3) next to the map they affect.

### Pillar 3: Reproducible infrastructure
`scripts/sim_log_record.sh` writes a header and footer into every log with the simulator, mode, testcase define, plusargs and a `REPRODUCE` command. A real artifact from the repo:

```text
[SIM-LOG] REPRODUCE from ASIC_RTL/:
[SIM-LOG]   cd .../ASIC_RTL && make simulate-directed-only SIMULATOR=VERILATOR TESTCASE=TESTCASE_SANITY_PRECHECK SIM_LOG_TAG=DIRECTED_ONLY_SANITY_PRECHECK SIM_PLUSARGS="+DIRECTED_ONLY +NO_VCD"
...
[TB][RESULT] TEST PASS: directed
```

The Azure pipeline calls the same make targets a laptop does (`make compile`, `make mini-regress`, `make full-regress` on the CVA6 tree).

### Pillar 4: Realistic paths
No `force` in any testcase. Directed stimulus enters at the core master port. AI operands go through `REG_STREAM_DATA`. Lane-aware helpers pick `wstrb` from `addr[2]` to match the bridge (`wr_upper` from strobes, `rd_upper` from `addr[2]`).

**Figure 2: How one log becomes a merge decision.**
```mermaid
flowchart LR
    T["make directed-regress"] --> R["one run per test<br/>sim_log_record.sh header"]
    R --> LOG["artifacts/*.log<br/>REPRODUCE line"]
    LOG --> P["regress_summary.py"]
    P --> C{"marker found?"}
    C -->|"TEST PASS"| PS["PASS"]
    C -->|"TEST FAIL or fatal"| FL["FAIL"]
    C -->|"none or empty"| UK["UNKNOWN"]
    PS --> O{"fail == 0 and unknown == 0<br/>and pass > 0"}
    FL --> O
    UK --> O
    O -->|"yes"| OK["OVERALL: PASS"]
    O -->|"no"| NO["OVERALL: FAIL"]
```

## Failure / Debug Story
Each pillar exists because of a specific failure earlier in the series.

| Failure mode | Where it bit | Rule it produced |
|--------------|--------------|------------------|
| Log ended without a verdict and was read as green | early regress scripts | UNKNOWN counts as failure |
| Test forced the peripheral port it was meant to verify | v0 GPIO and UART tests | stimulus only at the core master port |
| Wrong AXI lane wrote the neighbour register | `+0x38` STREAM_DATA, RESULT readback | lane-aware helpers in TB and firmware |
| Failing run could not be rerun the same way | early debug loops | REPRODUCE line in every log |
| IP passed its own TB, failed in the SoC | xAI package handoff | flat filelist, integration doc, SoC tests |
| A feature quietly "almost done" | ucode, observability CSRs | phase-gated `OPEN_TASKS.md` |

The audit for this article also found where the rules have drifted. After the move under `Archive/`, the default `XAI_PKG_ROOT` no longer resolves. The integration doc's AI register table stops at `0x20` while the RTL decodes up to `0x38`. A product-grade process still needs someone to run it.

**Figure 3: Sweat, register, reality.**
```mermaid
flowchart LR
    subgraph SW["Sweat"]
        A1["lane bugs"]
        A2["false PASS"]
        A3["force hooks"]
    end
    subgraph RG["Register"]
        B1["CSR maps and STATUS truth"]
        B2["STREAM_DATA"]
        B3["observability plan"]
    end
    subgraph RE["Reality"]
        C1["UNKNOWN is FAIL"]
        C2["golden models"]
        C3["phase gates"]
    end
    A1 --> B1
    A2 --> C1
    A3 --> B2
    B1 --> C2
    B3 --> C3
```

## What Changed

| Area | Before | After |
|------|--------|-------|
| Verdict | grep for "PASS" by eye | `[TB][RESULT]` marker, `regress_summary.py`, OVERALL line |
| Test lists | hand-maintained | auto-discovered from `tc_*.svh` and `test_*.c` (xAI excluded, run by its own target) |
| CPU budget | ad hoc | fast: 5 tests × 1.5M cycles; full: 7M cycles per test; xAI CPU: 20M |
| Rerun | memory and shell history | REPRODUCE line in every log |
| Deferred work | "we'll get to it" | `OPEN_TASKS.md` phases with exit criteria |

The phase gates in `OPEN_TASKS.md`:

| Phase | Goal | Exit criteria (as written) |
|-------|------|----------------------------|
| 1 Genesys2 demo | repeatable board demo | three cold boots; UART banner + GPIO `0xA5` marker without re-synth |
| 2 xAI product | vision to AI data path on FPGA, not CSR-only | named demo (frame in, score out on UART), reproducible from a release tag |
| 3 ASIC signoff | tapeout-ready RTL + verification closure | frozen tag; regress summaries PASS; signoff waivers documented |

**Figure 4: Release-candidate gate.**
```mermaid
flowchart TD
    RC["Release candidate"] --> G1{"directed-regress<br/>OVERALL PASS?"}
    G1 -->|"no"| STOP["Not a release"]
    G1 -->|"yes"| G2{"cpu-regress full cycles<br/>OVERALL PASS?"}
    G2 -->|"no"| STOP
    G2 -->|"yes"| G3{"product includes xAI?"}
    G3 -->|"yes"| G4{"xai-directed-regress<br/>OVERALL PASS?"}
    G3 -->|"no"| G5
    G4 -->|"no"| STOP
    G4 -->|"yes"| G5{"Phase N exit criteria met<br/>and no open P1?"}
    G5 -->|"no"| STOP
    G5 -->|"yes"| SHIP["Tag and record"]
```

What "product-grade" does not cover yet, all written down:
- Real FCN/ANN/CNN microcode hex: queued in `OPEN_TASKS.md`; `ucode_loaded` is a timer in the behavioural model.
- AI DONE interrupt service routine: "Partial" in Phase 2.
- 128-bit AXI: deferred until LPDDR5 Stage 2 or a wide master needs it.
- `riscv-dbg` on the SoC64-M FPGA netlist: template only.
- The encrypted vision pipeline delivery: not in the Verilator regress; the behavioural package stands in.

## Repro / Checklist
From `SoC64/Archive/Simple_RISCV_System/ASIC_RTL`:

```bash
make directed-regress            # 18 auto-discovered tc_*.svh, then the summary
make cpu-regress-fast            # gpio_walk sanity_precheck uart_hello lpddr5_behav dma_memcpy at 1.5M cycles
make cpu-regress                 # all auto-discovered CPU tests at 7M cycles
make xai-directed-regress XAI_PKG_ROOT=<repo>/SoC64/IP/xAI_VISION_Behavioural \
  MIPI_CSI2_ROOT=<repo>/SoC64/IP/MIPI_CSI-2/Behavioural_RTL
```

- [ ] `directed_regress_summary.txt` says `OVERALL: PASS`
- [ ] `cpu_regress_summary.txt` says `OVERALL: PASS` at full cycles
- [ ] xAI regress if the product includes xAI
- [ ] Phase exit criteria in `OPEN_TASKS.md` met as written
- [ ] No open P1 in `INTEGRATION.md`
- [ ] FPGA bitstream smoke if shipping a hardware demo
- [ ] Docs diffed against RTL for every register touched since the last tag

## Lessons
1. Define evidence before you add tests. A test without a machine-readable verdict is a demo.
2. Make "no result" a failure. It is the cheapest rule with the biggest payoff.
3. Put the rerun command in the log. Debug time drops when nobody has to reconstruct a run.
4. Write the limits down with the same care as the features. Phase gates turn "not yet" into a plan.
5. Inject stimulus where the CPU would. Everything downstream should be the RTL you ship.
6. Re-audit the process itself. Paths move, docs drift, and a gate that cannot run is not a gate.

## CTA
Write your own four pillars: evidence, contracts, reproducibility, realistic paths. Next to each, name the file or target that enforces it. Any pillar without a file is a habit, not a process. Fix that one first.
