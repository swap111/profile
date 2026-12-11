# From Force Hooks to Real Paths: A Migration Story: My Experiences From The Past: Sweat To Register To Reality

**Category:** Verification Methodology · **Level:** Advanced · **Read time:** 9 min
**Related:** [07 Directed-only verification mode](07-directed-only-verification-mode.html) · [08 MMIO vs forced signal injection](08-mmio-vs-forced-signal-injection.html) · [27 Adding STREAM_DATA safely](27-adding-stream-data-register-safely.html) · 49 Directed-only quiesce core · [25 Deferred work and OPEN_TASKS](25-deferred-work-open-tasks-discipline.html)

## Hook
Hierarchical `force` in SystemVerilog gets a block alive in an afternoon. It also lets a test skip the exact logic you will ship.
We moved our SoC testbench off force in three steps. We did not remove it. We moved it to one boundary, and we can count every remaining use.

## At a Glance
- **Problem:** early directed tests forced peripheral ports (`gpio_awvalid`, `uart_wdata`) and the AI engine's AXI-Stream input. They bypassed the interconnect, the AXI-to-AHB bridge and the CSR decode.
- **Root cause:** force is the fastest way to stimulate a block before a bus path exists, and nobody scheduled its removal.
- **Fix:** v0 slave-side force removed; v1 all directed traffic driven at the core master port (`core_*`) and through the real interconnect; v2 AI operands written through `REG_STREAM_DATA` MMIO, with the old force kept behind `+XAI_S_AXIS_OPERAND`.
- **Result:** in the SoC64-M testbench every remaining `force` targets the core master port or sits behind one plusarg: 8 in `tb_asic_top.sv`, 28 in `tb_helpers.sv`, 4 in `tb_xai_vision_helpers.svh`.

## Context
The SoC is SoC64-M: a simple RV64I core, a 16-slot AXI interconnect, a slot-15 AHB aperture (`0xA000_0000`–`0xA000_FFFF`) and AHB peripherals behind `axi_to_ahb_bridge` (tree archived 23 Sep 2026). Directed tests run with `+DIRECTED_ONLY`, where the core keeps running but its AXI master outputs are overridden by the testbench.

| Generation | Stimulus point | What the test proves |
|------------|----------------|----------------------|
| v0 | `force` on slave ports (`i_dut.gpio_*`, `i_dut.uart_*`) | the peripheral RTL alone |
| v1 | `force` on `i_dut.core_*` master port, TB drives AW/W/AR | interconnect decode, bridge, CSR map |
| v2 | CSR writes through v1, including `REG_STREAM_DATA` | the software-visible operand path |

**Figure 1: Where each generation injects stimulus.**
```mermaid
flowchart LR
    CORE["simple_riscv_core<br/>AXI master"] --> CM["core_* port"]
    CM --> XBAR["axi_interconnect"]
    XBAR -->|"0x9000_2000"| GPIO["gpio"]
    XBAR -->|"slot 15"| BR["axi_to_ahb_bridge"]
    BR --> AHB["ahb_interconnect_16"]
    AHB -->|"slot 6"| AI["AI engine CSRs<br/>0xA000_6000"]
    AI --> MUX["Operand mux"]
    AXIS["s_axis_t* port"] --> MUX
    V0["v0: force slave ports"] -.-> GPIO
    V1["v1: force core_* in DIRECTED_ONLY"] -.-> CM
    V2X["legacy: force s_axis_tvalid"] -.-> AXIS
```

## How It Works
**v0 removal.** The simulation README states the rule:

> Directed tests must drive the core AXI master (`core_*` → `axi_interconnect` → slave). They must not `force` peripheral nets such as `i_dut.gpio_awvalid` or `i_dut.uart_wdata`.

The GPIO test (`tc_gpio_control.svh`, 10 iterations) now goes through `gpio_write`, which calls `axi_lite_master_*` at the system address `0x9000_2000`.

**v1 master quiesce.** In `+DIRECTED_ONLY`, `tb_asic_top.sv` parks the core's master outputs:

```systemverilog
// ASIC_Simulation/tb/tb_asic_top.sv
task automatic quiesce_core_master_axi();
    force i_dut.core_awvalid = 1'b0;
    force i_dut.core_wvalid  = 1'b0;
    force i_dut.core_arvalid = 1'b0;
    ...
```

Each `axi_lite_master_write` then forces one AW+W beat onto `core_*`, re-forces address and data every cycle until `core_bvalid`, and releases. The guard is 500 cycles before `$fatal`. The force is still there, but it sits at the one boundary where the CPU would drive the bus, so everything downstream is real RTL.

**v2 operand path.** The AI engine test no longer forces the stream port by default:

```systemverilog
// ASIC_Simulation/tb/tb_xai_vision_helpers.svh
task tb_xai_push_cpu_operand(input logic [31:0] data);
  if ($test$plusargs("XAI_S_AXIS_OPERAND")) begin
    ... wait s_axis_tready ...
    force `SOC64_TB_XAI.s_axis_tvalid = 1'b1;
    force `SOC64_TB_XAI.s_axis_tdata  = data;
    ...
  end else begin
    xai_ai_push_operand_word(data);   // -> xai_ai_stream_write -> REG_STREAM_DATA
  end
endtask
```

| Force site | Count | Target | Class |
|------------|-------|--------|-------|
| `tb_asic_top.sv` | 8 | `core_*` valids, addr, data | quiesce |
| `tb_helpers.sv` | 28 | `core_*` AW/W/AR channels | master BFM at the core port |
| `tb_xai_vision_helpers.svh` | 4 | `s_axis_tvalid/tdata/tlast` | functional bypass, plusarg only |
| `testcases/*.svh` | 0 | none | none |

**Figure 2: One directed write in v1.**
```mermaid
sequenceDiagram
    participant TB as tb_helpers axi_lite_master_write
    participant CP as core_* port
    participant XB as axi_interconnect
    participant SL as Slave
    TB->>CP: force awaddr, wdata, wstrb, valids low
    TB->>CP: next clock force awvalid and wvalid high
    CP->>XB: AW and W beat
    XB->>SL: decoded slot
    loop until core_bvalid or 500 cycles
        TB->>CP: re-force addr, data, strb
    end
    SL-->>XB: BRESP
    XB-->>TB: core_bvalid and core_bresp
    TB->>CP: valids low, wait 2 clocks, release all
```

## Failure / Debug Story
The case that made us keep an A/B switch was the AI operand path. The golden CNN test (`tc_xai_nn_simple_cnn`) matched with the forced stream port. The first MMIO run did not.

It was not a compute bug. Two properties of the real path were invisible through force:

1. The bridge picks the AHB word from the write strobes. A low-lane strobe at `+0x38` lands on `+0x34`, which ignores writes.
2. The MMIO hold in front of the FIFO is one word deep and drops a second write while full. The force path waited on `s_axis_tready`, so it never overran anything.

Because we could run the same test both ways with one plusarg, the question "is the golden model wrong?" was answered in one comparison. Without the A/B run, the natural move would have been to adjust the model to match the new result.

**Figure 3: The A/B triage that saved the golden model.**
```mermaid
flowchart TD
    G["Golden test: tc_xai_nn_simple_cnn"] --> A["Run with +XAI_S_AXIS_OPERAND"]
    G --> B["Run default MMIO path"]
    A --> AR{"RESULT == golden?"}
    B --> BR{"RESULT == golden?"}
    AR -->|"yes"| M["Model and compute OK"]
    BR -->|"no"| P["Difference is in the path"]
    M --> P
    P --> L["Check lane: wstrb vs addr[2]"]
    P --> H["Check hold: writes dropped while full"]
    L --> F["Fix the path or the helper"]
    H --> F
    F --> NOT["Do not touch the golden model"]
```

## What Changed

| Item | Before | After |
|------|--------|-------|
| Peripheral stimulus | `force i_dut.gpio_*`, `i_dut.uart_*` | `gpio_write`, `uart_write` over `axi_lite_master_*` |
| Waveform checks | `gpio_*` in isolation | `core_awvalid`, `core_wvalid`, `core_awaddr`, interconnect `slaveN_*` |
| AI operands | `force s_axis_tvalid/tdata` | `xai_ai_stream_write` to `0xA000_6038` |
| Legacy force | default | behind `+XAI_S_AXIS_OPERAND` |
| Remaining debt | not tracked | "Gradually replace force-based directed accesses with master-side AXI BFMs" in `docs/ARCHITECTURE.md` |
| CVA6 tree | n/a | same rule: helpers force only the core's crossbar port `slave[0]` |

**Figure 4: Migration procedure.**
```mermaid
flowchart LR
    S1["1 Classify each force<br/>quiesce, BFM, or bypass"] --> S2["2 Build the real path<br/>CSR or bus helper"]
    S2 --> S3["3 Run A/B on the same golden test"]
    S3 --> S4["4 Fix path differences<br/>lane, backpressure, settle"]
    S4 --> S5["5 Make real path the default<br/>force behind a plusarg"]
    S5 --> S6["6 Record removal in ARCHITECTURE or OPEN_TASKS"]
    S6 --> S7["7 Delete the plusarg"]
```

Step 7 has not happened yet. `+XAI_S_AXIS_OPERAND` is still in both the archived tree and the CVA6 tree.

## Repro / Checklist
From `SoC64/Archive/Simple_RISCV_System/ASIC_RTL` (pass `XAI_PKG_ROOT` and `MIPI_CSI2_ROOT` explicitly after the move under `Archive/`):

```bash
# Default: real MMIO operand path
make simulate-directed-only TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN XAI_VISION=1

# Legacy force path, for comparison
make simulate-directed-only TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN XAI_VISION=1 SIM_PLUSARGS="+XAI_S_AXIS_OPERAND"

# Inventory every force in the TB
rg -n "force " ../ASIC_Simulation/tb ../ASIC_Simulation/testcases
```

- Classify each force as quiesce, master BFM or functional bypass. Only the last needs migration.
- No force in `testcases/`. Keep stimulus mechanics in helpers so they can be counted.
- Every bypass sits behind a named plusarg and an exit line in a tracked doc.
- A migration PR shows both logs from the same golden test.
- Probe the master port and the interconnect in waveforms, not only the target peripheral.

## Lessons
1. Force is acceptable at the boundary you are replacing (the CPU master), and suspect everywhere downstream of it.
2. Move force out of tests and into helpers first. You cannot remove what you cannot count.
3. A force path that waits on a ready signal hides every backpressure rule of the real path.
4. Keep the old path behind a plusarg until the new one matches the golden model. Then delete it, or it becomes permanent.
5. When a golden test breaks during a stimulus migration, suspect the path before the model.

## CTA
Run `rg -n "force "` over your testbench and sort the hits into three bins: quiesce, master BFM, functional bypass. Pick the bypass with the most traffic and give it a plusarg, an A/B run and a removal date.
