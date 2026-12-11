# From IP Testbench to SoC Regression: Bridging xAI Vision: My Experiences From The Past: Sweat To Register To Reality

**Category:** SoC Integration / Build Flow · **Level:** Intermediate · **Read time:** 9 min
**Related:** [11 Tests that catch integration bugs](11-tests-that-catch-integration-bugs.html) · [15 Mixed-width readback](15-robust-result-readback-mixed-width.html) · [20 Fast-sim parameterization](20-fast-sim-parameterization-tradeoffs.html) · [21 CSR smoke to E2E golden](21-csr-smoke-to-e2e-golden.html) · [28 Integration-ready IP](28-integration-ready-ip-definition.html)

## Hook
The xAI vision + AI engine package passed its own integrated testbench. The first time we compiled it inside the SoC, the module name in `asic_top.v` was wrong, the ports were named differently, the TB helpers pointed at signals that did not exist, and the package root in the Makefile pointed at the wrong directory.
None of that is RTL logic. All of it blocks integration. The bridge between an IP testbench and a SoC regression is a deliverable, and it decays if nobody owns it.

## At a Glance
- **Problem:** IP-level green did not mean SoC-level green. The gap was filelists, defines, names, hierarchical TB references and bus path behaviour.
- **Root cause:** the IP was verified with its own top (`tb_xai_vision_integrated`) and its own BFMs. The SoC reaches it through AXI, the AXI-to-AHB bridge and the AHB slot decoder.
- **Fix:** one switch (`XAI_VISION=1`), one flat RTL-only filelist (`xai_vision_all.f`), a set of SoC testcases (`tc_xai_*.svh`) with CPU mirrors (`test_xai_*.c`), and regress targets.
- **Result:** 13 xAI directed testcases and 12 CPU firmware mirrors run in the SoC. Later, moving the tree into an archive broke two relative paths, which shows the bridge needs upkeep.

## Context
The IP is `SoC64/IP/xAI_VISION_Behavioural`. Its top, `xai_vision_ahb_top`, has two AHB-Lite slave ports. The vision port goes through `ahb_to_axi_lite_bridge` into `video_pipeline_axi_top`; the AI port goes natively into `axi_ai_engine_top`. The vision pipeline feeds the AI engine's operand input directly over the `ai_opmem_*` bus.

In the SoC64-M SoC (`asic_top`, archived 23 Sep 2026) the two ports occupy AHB slots 5 and 6. Without `ENABLE_XAI_VISION` those slots are stubs that answer with an AHB ERROR response.

**Figure 1: The IP inside the SoC.**
```mermaid
flowchart LR
    CPU["simple_riscv_core"] --> XB["axi_interconnect"]
    XB -->|"slot 15"| BR["axi_to_ahb_bridge"]
    BR --> AHB["ahb_interconnect_16"]
    AHB -->|"slot 5<br/>0xA000_5000"| VP["vis_h* port"]
    AHB -->|"slot 6<br/>0xA000_6000"| AP["ai_h* port"]
    subgraph XAI["xai_vision_ahb_top (i_xai_cohesive)"]
        VP --> A2L["ahb_to_axi_lite_bridge"] --> VPT["video_pipeline_axi_top"]
        AP --> AIE["axi_ai_engine_top"]
        VPT -->|"ai_opmem_* bus"| AIE
    end
    MIPI["MIPI CSI-2 behavioural stack<br/>(TB side)"] -->|"mipi_pixel_*"| VPT
    AIE -.->|"irq_ai_done"| T["TB probe only"]
    VPT -.->|"irq_vision_frame_done"| T
```

The IRQ lines are worth a note. In `asic_top.v` they are declared and connected to the IP but not to the PLIC; the PLIC sources are `{uart_irq, gpio_irq, ext_interrupts[29:0]}`. The TB observes them through hierarchical references (`tb_xai_irq_ai_done()`). `OPEN_TASKS.md` lists "wire xAI completion → PLIC → handler" as Phase 2 work.

## How It Works
One Makefile switch pulls the IP in (`ASIC_RTL/Makefile`):

```makefile
XAI_PKG_ROOT ?= $(abspath ../../IP/xAI_VISION_Behavioural)
ifneq ($(XAI_VISION),)
  XAI_VISION_DEFINES = +define+ENABLE_XAI_VISION +define+XAI_VISION_COHESIVE +define+XAI_AI_FAST_SIM
  XAI_VISION_FILELIST = -F $(XAI_PKG_ROOT)/sim/filelists/xai_vision_all.f
  MIPI_CSI2_ROOT ?= $(abspath ../../IP/MIPI_CSI-2/Behavioural_RTL)
  XAI_TB_EXTRA = -F $(MIPI_CSI2_ROOT)/sim/filelists/mipi_csi2_stack.f
  ifdef USE_LEGACY_MIPI_PIXEL_BFM
    XAI_TB_EXTRA += $(XAI_PKG_ROOT)/AXI_Vision_Pipeline/tb/common/mipi_camera_bfm.v
  endif
endif
```

The pieces and what each one owns:

| Layer | File | Role |
|-------|------|------|
| Switch | `ASIC_RTL/Makefile` | `XAI_VISION=1`, defines, filelists, `xai-directed-regress`, `xai-cpu-regress` |
| RTL list | `sim/filelists/xai_vision_all.f` | 27 RTL files, no TB, no nested `-f` |
| IP-only list | `sim/filelists/xai_vision_integrated.f` | Same RTL plus one `-F` to the MIPI stack and the IP TB/BFMs |
| SoC top | `ASIC_RTL/asic_top.v` | Instantiates `i_xai_cohesive` on AHB slots 5/6 |
| Fast-sim size | `+define+XAI_AI_FAST_SIM` | 2 clusters x 2 cores x 8 MACs, FIFO depth 8 (default 8 x 8 x 2048, depth 16) |
| TB glue | `tb/tb_xai_vision_helpers.svh`, `tb/tb_helpers.sv` | Hierarchical probes, MIPI frame drive, CSR helpers |
| Tests | `testcases/tc_xai_*.svh` (13) | SoC directed |
| Firmware | `software/testcases/simple_core_cpu_tests/test_xai_*.c` (12) | CPU mirrors |

The IP standalone flow is separate: `sim/integration/run_integrated_verilator.ps1` builds `tb_xai_vision_integrated` from `xai_vision_integrated.f` with four testcases (vision-to-AI E2E, CPU operand load, XBAR feedback, mux source switch).

**Figure 2: Two tops, one RTL list.**
```mermaid
flowchart TD
    RTL["27 RTL files<br/>vision + AI + bridge + top"] --> ALL["xai_vision_all.f<br/>RTL only, flat"]
    RTL --> INT["xai_vision_integrated.f<br/>RTL + MIPI stack + IP TB"]
    INT --> IPT["tb_xai_vision_integrated<br/>run_integrated_verilator.ps1"]
    ALL --> SOC["tb_asic_top + asic_top<br/>make XAI_VISION=1"]
    MS["mipi_csi2_stack.f"] --> INT
    MS --> SOC
    IPT --> R1["IP green:<br/>AHB BFM drives the slave directly"]
    SOC --> R2["SoC green:<br/>AXI, bridge, AHB decoder, CPU firmware"]
```

## Failure / Debug Story
`INTEGRATION.md` keeps a dated list of "SOC integration fixes" from 25 May 2026. Every item is glue, not logic:

- `ASIC_RTL/Makefile`: the package root, the filelist name and the BFM path were wrong.
- `asic_top.v`: it instantiated `xai_cohesive_ahb_top`; the module is `xai_vision_ahb_top`. Clock, reset, port prefixes (`vis_h*`, `ai_h*`) and IRQ names also changed.
- `tb_xai_vision_helpers.svh`: hierarchical references did not match the RTL signal names.
- `xai_vision_all.f`: created as a flat, RTL-only list "(no nested `-f` includes)" for SoC use.
- `test_api_methods_common.h`: `mmio32_read`/`mmio32_write` had to move above their first use.
- `ahb_lite_ai_ctrl.v`: an AHB protocol bug in the read path and write sampling.

The next day the CPU path exposed the bridge lane bug described in article 15: directed CSR tests passed, CPU readback returned zero. The IP testbench could never have shown it, because its AHB BFM never went through a 64-bit to 32-bit bridge.

Then the tree moved. When the simple-core SoC was archived under `SoC64/Archive/`, two relative defaults went stale: the archived Makefile's `XAI_PKG_ROOT` (`../../IP/...`) now points inside `Archive/`, and the IP's own forwarding `Makefile` still points `SOC_RTL_DIR` at `../../Simple_RISCV_System/ASIC_RTL`. Nothing in the RTL changed, and the build broke anyway.

**Figure 3: Where IP-green and SoC-green diverge.**
```mermaid
flowchart TD
    A["IP TB passes"] --> B{"Compiles in SoC?"}
    B -- no --> B1["Names, ports, filelist, package root"]
    B -- yes --> C{"Directed SoC test passes?"}
    C -- no --> C1["Address map, slot decode,<br/>TB hierarchical refs"]
    C -- yes --> D{"CPU firmware test passes?"}
    D -- no --> D1["Bridge lanes, wstrb,<br/>firmware access width"]
    D -- yes --> E{"IRQ reaches the CPU?"}
    E -- no --> E1["Not wired to PLIC yet<br/>tracked as Phase 2"]
    E -- yes --> F["Integrated"]
```

## What Changed

| Before | After |
|--------|-------|
| IP verified only with its own BFM top | Same RTL also compiled into `asic_top` with `XAI_VISION=1` |
| Filelist with nested includes | `xai_vision_all.f`: flat, RTL only |
| TB forces on `s_axis_*` for CPU operands | `REG_STREAM_DATA` (0x38) written through the core AXI master; force path kept behind `+XAI_S_AXIS_OPERAND` for debug |
| One test per feature at IP level | `tc_xai_*` directed plus `test_xai_*` CPU mirror at SoC level |
| Paths assumed a fixed tree layout | Still assumed; the archive move broke them (fix: pass `XAI_PKG_ROOT` explicitly) |

**Figure 4: The bridge as a checklist pipeline.**
```mermaid
flowchart LR
    S1["Flat RTL filelist"] --> S2["One make switch<br/>plus defines"]
    S2 --> S3["Top instantiation<br/>names and ports"]
    S3 --> S4["TB probes match RTL"]
    S4 --> S5["CSR smoke directed"]
    S5 --> S6["CPU mirror"]
    S6 --> S7["Regress target<br/>and summary"]
    S7 --> S8["Path check after any tree move"]
```

## Repro / Checklist
From `ASIC_RTL/` of the archived tree (pass the package roots explicitly after the archive move):

```bash
X=XAI_PKG_ROOT=/path/to/SoC64/IP/xAI_VISION_Behavioural
M=MIPI_CSI2_ROOT=/path/to/SoC64/IP/MIPI_CSI-2/Behavioural_RTL

# CSR smoke first
make simulate-directed-only XAI_VISION=1 $X $M TESTCASE=TESTCASE_XAI_AI_ENGINE_CSR SIM_PLUSARGS="+NO_VCD"

# All xAI directed tests, then CPU mirrors
make xai-directed-regress $X $M
make xai-cpu-regress $X $M
```

IP standalone (PowerShell, from the IP root): `.\sim\integration\run_integrated_verilator.ps1 -Testcase CPU_LOAD_OPERAND`

- `grep -c '^-f\|^-F' sim/filelists/xai_vision_all.f` must print 0.
- Run the CSR smoke (`tc_xai_ai_engine_csr`) before any golden or E2E test.
- Diff the IP top's port list against the SoC instantiation whenever the IP changes.
- Check that every hierarchical path in the TB helpers still exists (`i_dut.i_xai_cohesive.*`).
- Keep the regress list and the firmware set in sync. `XAI_VISION_REGRESS_TESTS` includes `xai_nn_simple_cnn`, which has no `test_xai_*.c` mirror, so `xai-cpu-regress` cannot stage it.
- After moving a tree, rebuild once from a clean clone before calling it done.

## Lessons
1. IP sign-off is necessary; SoC sign-off is what the product needs. Budget for the glue.
2. Most first-compile failures are names, ports and paths. A diffable port list prevents half of them.
3. A flat RTL-only filelist is the contract between the IP and every consumer.
4. Only the SoC path exercises the real bus. CPU firmware tests found what the IP BFM could not.
5. Relative paths are a dependency on the directory layout. Moving a tree is a change that needs a regression run.

## CTA
Before you call an IP "integrated", write down the exact `make` line that compiles it inside the SoC top and runs one CPU firmware test against it. If you cannot write that line, it is not integrated yet.
