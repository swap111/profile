# What "Integration-Ready IP" Actually Means: My Experiences From The Past: Sweat To Register To Reality

**Category:** IP Integration / Handoff · **Level:** Intermediate · **Read time:** 9 min
**Related:** [16 IP TB to SoC regression bridge](16-ip-tb-to-soc-regression-bridge.html) · [12 Register offset change management](12-register-offset-change-management.html) · [25 Deferred work and OPEN_TASKS](25-deferred-work-open-tasks-discipline.html) · [27 Adding STREAM_DATA safely](27-adding-stream-data-register-safely.html) · 98 xAI vision AHB dual slave · 105 AI CSR readback P1

## Hook
"Works in our testbench" is where IP handoff starts, not where it ends.
Our xAI vision + AI engine package came with a two-page integration doc, a flat filelist and a fix log. That got it into the SoC in days. An audit five months later shows the same doc is now the thing that is out of date.

## At a Glance
- **Problem:** behavioural IP that passed its own testbench did not compile or behave the same inside the SoC.
- **Root cause:** nested filelists, renamed modules and ports, hierarchical TB paths, and a CPU bus path the IP testbench never exercised.
- **Fix:** a one-file contract (`docs/INTEGRATION.md`) with memory map, mux table, IRQ list, a dated fix log and numbered open items, plus a flat RTL-only filelist and a one-switch SoC build (`XAI_VISION=1`).
- **Result:** 13 SoC-level xAI directed tests run with one `make` target. The contract has drifted: it lists 9 AI registers when the RTL decodes 15, and its IRQ "to PLIC" arrows are not wired in the SoC top.

## Context
The package is `SoC64/IP/xAI_VISION_Behavioural`: a vision pipeline (frame buffer, line buffer, ISP, tensor packer, egress FIFO) and a parametric AI engine, joined in `xai_vision_ahb_top`. It exposes two AHB-Lite slaves: vision CSRs on slot 5 (`0xA000_5000`, through an AHB to AXI-Lite bridge) and AI engine CSRs on slot 6 (`0xA000_6000`, native AHB). It drives `irq_vision_frame_done` and `irq_ai_done`.

The consumer was the SoC64-M SoC (`asic_top.v`, simple RV64I core, archived 23 Sep 2026). With `XAI_VISION` unset, slots 5 and 6 stay default stubs.

**Figure 1: What the integrator receives.**
```mermaid
flowchart LR
    subgraph PKG["xAI_VISION_Behavioural package"]
        DOC["docs/INTEGRATION.md<br/>map, mux, IRQs, fix log, P1-P3"]
        FL["sim/filelists/xai_vision_all.f<br/>flat, RTL only"]
        TOP["rtl/xai_vision_ahb_top.v"]
        IPTB["IP testbenches<br/>8 AI + 7 vision + 4 integration"]
    end
    subgraph SOC["SoC64-M SoC"]
        MK["ASIC_RTL/Makefile<br/>XAI_VISION=1"]
        AT["asic_top.v<br/>AHB slots 5 and 6"]
        TBX["tb_xai_vision_helpers.svh<br/>tb_helpers.sv"]
        TC["13 tc_xai_*.svh"]
    end
    FL --> MK
    TOP --> AT
    DOC --> TBX
    MK --> TC
    IPTB -.->|"not reused at SoC level"| TC
```

## How It Works
The contract is a list of things an integrator must be able to do without calling the IP owner.

| # | Criterion | What the package provides | Evidence |
|---|-----------|---------------------------|----------|
| 1 | Find the memory map | Slot table plus per-register tables | `INTEGRATION.md` "SOC Memory Map" |
| 2 | Compile with one list | `xai_vision_all.f`, 39 lines, no nested `-f` | the filelist header says "RTL-only for SOC-level integration" |
| 3 | Enable with one switch | `XAI_VISION=1` adds `+define+ENABLE_XAI_VISION +define+XAI_VISION_COHESIVE +define+XAI_AI_FAST_SIM` and `-F .../xai_vision_all.f` | `ASIC_RTL/Makefile` |
| 4 | Know the IRQs | `irq_vision_frame_done`, `irq_ai_done` | block diagram in `INTEGRATION.md` |
| 5 | Know the limits | P1 CPU CSR readback, P2 weight-load test, P3 ResNet-50 E2E | "Open Items" |
| 6 | Run a SoC test | 13 `tc_xai_*` tests | `XAI_VISION_REGRESS_TESTS` in the Makefile |
| 7 | Match software headers | `AI_REG_*` in `test_api_methods_common.h` | same offsets as the doc table |

The SoC side of the switch:

```make
# ASIC_RTL/Makefile
XAI_VISION ?=
ifneq ($(XAI_VISION),)
  XAI_VISION_DEFINES = +define+ENABLE_XAI_VISION +define+XAI_VISION_COHESIVE +define+XAI_AI_FAST_SIM
  XAI_VISION_FILELIST = -F $(XAI_PKG_ROOT)/sim/filelists/xai_vision_all.f
...
xai-directed-regress:
	$(MAKE) directed-regress XAI_VISION=1 \
	  DIRECTED_REGRESS_TESTS="$(XAI_VISION_REGRESS_TESTS)" SIM_PLUSARGS="+NO_VCD $(SIM_PLUSARGS)"
```

**Figure 2: The handoff flow we use now.**
```mermaid
flowchart TD
    D["IP drop arrives"] --> C1{"INTEGRATION.md has<br/>map, mux, IRQ, limits?"}
    C1 -->|"no"| R1["Reject: return to IP team"]
    C1 -->|"yes"| C2{"Flat RTL filelist<br/>no nested -f?"}
    C2 -->|"no"| R1
    C2 -->|"yes"| B["make compile XAI_VISION=1"]
    B --> C3{"At least one SoC tc_*<br/>per major feature?"}
    C3 -->|"no"| R2["Write the SoC test first"]
    C3 -->|"yes"| RG["make xai-directed-regress"]
    RG --> C4{"OVERALL PASS?"}
    C4 -->|"no"| FX["Add a dated row to the fix log<br/>or a numbered open item"]
    FX --> RG
    C4 -->|"yes"| A["Accept, then diff doc vs RTL"]
```

## Failure / Debug Story
The first SoC build of the package did not work, and the integration doc's own fix log records why. Six files needed changes before anything ran:

| File | Recorded fix |
|------|--------------|
| `ASIC_RTL/Makefile` | `XAI_PKG_ROOT` pointed at the wrong package; filelist and BFM paths corrected |
| `ASIC_RTL/asic_top.v` | module renamed `xai_cohesive_ahb_top` to `xai_vision_ahb_top`; `clk/rst_n`, `vis_h*/ai_h*` and IRQ port names corrected |
| `tb_xai_vision_helpers.svh` | hierarchical references updated to real RTL names |
| `ahb_lite_ai_ctrl.v` | AHB read path made combinational; write sampling change recorded |
| `sim/filelists/xai_vision_all.f` | new flat RTL-only list, "no nested `-f` includes" |
| `test_api_methods_common.h` | `mmio32_read/write` moved before first use |

The nested filelist was the slowest of these. The IP testbench resolved its lists relative to its own directory. From the SoC Makefile, the same lists resolved somewhere else. Flattening to one list with paths relative to the list file removed the problem.

The bigger lesson came later. P1 says the CPU testcase reads back zero after writing CTRL and CFG0, while the IP testbench passes the same checks through a direct AHB BFM. The IP tests drive `hwdata` in the same cycle as `haddr`, which is not how a real AHB master behaves. A test that only uses a friendly BFM cannot certify the bus interface.

**Figure 3: Why IP-TB green did not mean SoC green.**
```mermaid
flowchart LR
    subgraph IPV["IP testbench path"]
        BFM["ahb_master_bfm<br/>hwdata with haddr"] --> CT1["ahb_lite_ai_ctrl"]
    end
    subgraph SOCV["SoC CPU path"]
        CPU["64-bit AXI master"] --> BR["axi_to_ahb_bridge<br/>lane from wstrb or addr[2]"]
        BR --> IC["ahb_interconnect_16"]
        IC --> CT2["ahb_lite_ai_ctrl"]
    end
    CT1 --> P1["CSR checks PASS"]
    CT2 --> P2["P1: readback 0 after write"]
```

## What Changed

| Aspect | First drop | After the fix log | Audit today |
|--------|-----------|-------------------|-------------|
| Filelist | nested lists, TB-relative | flat `xai_vision_all.f` | still flat, 39 lines |
| Build switch | manual defines | `XAI_VISION=1` | works; default `XAI_PKG_ROOT` breaks after the tree moved to `Archive/` |
| AI register table | n/a | 9 rows, `0x00`–`0x20` | RTL decodes 15 (`0x24`–`0x38` missing from the table) |
| Mux table, sel 1 | n/a | "`s_axis_*` AXI-Stream port" | SoC tests use `REG_STREAM_DATA` MMIO |
| IRQs | n/a | "to PLIC" in the diagram | `xai_irq_ai_done` is declared in `asic_top.v` but not routed to a PLIC source; AI DONE ISR is a pending Phase 2 task |
| Compatibility claim | n/a | "All 12 existing testcases continue to pass" | the SoC regress list has 13 xAI tests |
| Open items | none | P1, P2, P3 numbered | P1 still open |

**Figure 4: Integration-ready as a scorecard.**
```mermaid
flowchart LR
    S1["1 Map documented<br/>PARTIAL: 9 of 15 regs"] --> T["Score"]
    S2["2 Flat filelist<br/>YES"] --> T
    S3["3 One-switch build<br/>YES, path fix needed"] --> T
    S4["4 IRQ list<br/>NAMES ONLY, no PLIC index"] --> T
    S5["5 Limits explicit<br/>YES, P1-P3"] --> T
    S6["6 SoC tests<br/>YES, 13"] --> T
    S7["7 SW header matches<br/>MATCHES the stale doc"] --> T
```

## Repro / Checklist
From `SoC64/Archive/Simple_RISCV_System/ASIC_RTL`:

```bash
make compile SIMULATOR=VERILATOR XAI_VISION=1 \
  XAI_PKG_ROOT=<repo>/SoC64/IP/xAI_VISION_Behavioural \
  MIPI_CSI2_ROOT=<repo>/SoC64/IP/MIPI_CSI-2/Behavioural_RTL
make xai-directed-regress XAI_PKG_ROOT=<repo>/SoC64/IP/xAI_VISION_Behavioural \
  MIPI_CSI2_ROOT=<repo>/SoC64/IP/MIPI_CSI-2/Behavioural_RTL
```

IP-level integration tests (PowerShell, from the package root):

```powershell
.\sim\integration\run_all_integrated.ps1
```

- Reject a drop without a memory-map table, a mux or mode table, and an IRQ list with intended interrupt indices.
- Reject nested filelists. One list, paths relative to the list file, RTL only.
- Require at least one SoC-level `tc_*` per feature, driven by the real master, not only an IP BFM.
- Keep open items numbered (P1, P2...) in the same doc as the map.
- After every RTL register change, diff the register table against the decode `case` in RTL.
- Put the test count in the regress target, not in prose. "All 12 pass" goes stale; a Makefile list does not.

## Lessons
1. Integration-ready is a set of files and commands, not an adjective.
2. A flat filelist with file-relative paths is the cheapest handoff fix there is.
3. A dated fix log in the integration doc turns "it didn't build" into a searchable history.
4. An IP testbench that drives AHB data in the address phase cannot sign off the bus interface.
5. Arrows to "PLIC" in a diagram are not wiring. List the PLIC source number, or say it is not wired yet.
6. The contract doc needs an owner after the handoff, or it becomes the least accurate file in the repo.

## CTA
Score your last IP handoff against the seven criteria above. Then do the step most teams skip: diff the doc's register table against the RTL decode today. The gap tells you how long the contract has been unowned.
