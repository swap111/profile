# CSR Smoke to E2E Golden: Layering xAI Validation: My Experiences From The Past: Sweat To Register To Reality

**Category:** Validation Strategy / AI Accelerator · **Level:** Intermediate · **Read time:** 10 min
**Related:** [06 Golden self-check for AI](06-golden-self-check-for-ai.html) · [13 AI engine start sequence](13-ai-engine-start-sequence.html) · [16 IP TB to SoC regression](16-ip-tb-to-soc-regression-bridge.html) · [19 Verification helper design](19-verification-helper-task-design.html) · 102 xAI vision-AI E2E testcase

## Hook
Our integration notes for the xAI vision + AI engine contain one sentence that sums up layered validation: weight-loading tests via the CPU "Requires P1 fix first since they use the same CPU bus path".
P1 was a CSR readback bug. Nothing above it could be trusted until the bottom layer was fixed.

## At a Glance
- **Problem:** an end-to-end camera-to-AI test touches the MIPI model, the ISP, the operand bus, the AI engine, the AXI-to-AHB bridge and firmware at once. When it fails, it tells you almost nothing.
- **Root cause:** the lowest layer (can the CPU write and read a CSR?) was broken on the CPU path, and every higher test depended on it.
- **Fix:** 13 SoC directed tests arranged from CSR smoke to golden compute to E2E, each with a CPU firmware mirror where one exists, run bottom-up.
- **Result:** two tests compare a 64-bit result to a golden model with `$fatal`. The pyramid also exposed its own weak spot: several lower-tier tests use non-fatal checks, and some expect a register layout the slot no longer has.

## Context
The xAI package sits on AHB slots 5 (vision, `0xA000_5000`) and 6 (AI engine, `0xA000_6000`) of the archived SoC64-M SoC. The AI engine takes operands from one of three sources, selected by `CFG0[25:24]`: 0 = vision pipeline (`ai_opmem_*` bus), 1 = CPU (`REG_STREAM_DATA` at `+0x38`, or AXI-Stream in debug), 2 = internal crossbar feedback.

**Figure 1: Which test drives which path.**
```mermaid
flowchart LR
    MIPI["MIPI CSI-2 model"] --> VIS["Vision pipeline<br/>slot 5"]
    VIS -->|"sel 0: ai_opmem"| MUX["Operand mux<br/>CFG0 bits 25..24"]
    CPU["CPU or TB<br/>REG_STREAM_DATA 0x38"] -->|"sel 1"| MUX
    POOL["Memory pool feedback"] -->|"sel 2"| MUX
    MUX --> FIFO["Operand FIFO"] --> ENG["Clusters and cores"] --> RES["RESULT_LO, RESULT_HI"]
    T0["tc_xai_ai_engine_csr<br/>tc_xai_vision_cfg"] -.-> VIS
    T0 -.-> MUX
    T2["tc_xai_mipi_ai_stream"] -.-> MIPI
    T3["tc_xai_ai_cpu_operand<br/>tc_xai_nn_simple_cnn"] -.-> CPU
    T4["tc_xai_ai_xbar_feedback"] -.-> POOL
    T5["tc_xai_vision_ai_e2e"] -.-> RES
```

## How It Works
The 13 testcases in `ASIC_Simulation/testcases/`, grouped by what they prove:

| Tier | Testcase | What it does | Check style |
|------|----------|--------------|-------------|
| 0 CSR smoke | `tc_xai_ai_engine_csr` | CTRL=0x3, CFG0=0x8001, TARGET=0x4B0, readbacks, HW_CAP, input_sel 0/1/2, soft reset | non-fatal |
| 0 CSR smoke | `tc_xai_vision_cfg` | FRAME_SIZE, BLACK_LEVEL, GAIN, CTRL readback on slot 5 | non-fatal |
| 1 Config | `tc_xai_aon_cfg`, `tc_xai_nn_fcn_cfg`, `tc_xai_nn_ann_cfg`, `tc_xai_nn_cnn_cfg` | "ai_aon" register defaults and width/mux settings | non-fatal |
| 2 Plumbing | `tc_xai_mipi_ai_stream` | MIPI frame, `frame_done`, `ai_opmem` write count | non-fatal |
| 2 Plumbing | `tc_xai_ai_mux_switch`, `tc_xai_ai_soft_reset` | mux select readback; run, reset, run again | non-fatal |
| 3 Golden | `tc_xai_ai_cpu_operand`, `tc_xai_nn_simple_cnn` | 4 CPU operands, RESULT vs golden model, SAMPLES = 4 | **fatal** |
| 4 Multi-source | `tc_xai_ai_xbar_feedback` | layer 1 via CPU, layer 2 via feedback | non-fatal |
| 5 E2E | `tc_xai_vision_ai_e2e` | 16x8 MIPI frame, vision IRQ, AI run, RESULT display | non-fatal, result display only |

CPU firmware mirrors exist for 12 of them (`software/testcases/simple_core_cpu_tests/test_xai_*.c`); `xai_nn_simple_cnn` has none.

The golden tier is the heart of it. From `tc_xai_nn_simple_cnn.svh`:

```systemverilog
expected = tb_xai_golden_accum_4words(
    32'h0403_0201, 32'h0807_0605, 32'h0C0B_0A09, 32'h100F_0E0D, 8'd1);
xai_ai_csr_write(TB_XAI_AI_REG_CTRL, 32'h0000_0003);   // enable + irq_en
xai_ai_wait_ucode_loaded();
xai_ai_csr_write(TB_XAI_AI_REG_CFG0, 32'h0100_0401);   // mode 1, len 4, sel 1 (CPU)
xai_ai_csr_write(TB_XAI_AI_REG_CTRL, 32'h0000_0007);   // + start
...
xai_ai_wait_done();
xai_ai_read_result64(observed);
tb_check_u64_fatal("AI RESULT golden", $unsigned(observed), $unsigned(expected));
```

The golden model reproduces the hardware's round-robin dispatch for the 2 x 2 fast-sim array: word 0 to core 0, word 1 to core 2, word 2 to core 1, word 3 to core 3. It is shared with the IP-level testcase `AXI_AI_Engine/testcases/tc_simple_cnn_golden.vh`, so the IP and SoC tests agree on what "correct" means.

**Figure 2: The golden-tier sequence.**
```mermaid
sequenceDiagram
    participant TB as Testcase
    participant H as xai_ai helpers
    participant AI as AI engine slot 6
    participant G as Golden model
    TB->>G: tb_xai_golden_accum_4words, mode 1
    TB->>H: CTRL enable and irq_en
    H->>AI: poll STATUS until ucode_loaded
    TB->>H: CFG0 mode 1, len 4, sel CPU, then CTRL start
    loop 4 operands
        TB->>H: tb_xai_push_cpu_operand
        H->>AI: write REG_STREAM_DATA
    end
    H->>AI: poll STATUS until done
    H->>AI: read RESULT_LO then RESULT_HI
    TB->>TB: tb_check_u64_fatal observed vs expected
    TB->>AI: CTRL clear done and overflow
```

## Failure / Debug Story
`SoC64/IP/xAI_VISION_Behavioural/docs/INTEGRATION.md` keeps the open items in order:

- **P1:** the CPU version of the CSR smoke test read `0x00000000` for registers it had just written. The directed version passed. Suspected cause: the AXI-to-AHB bridge lane conversion. The fix (26 May 2026) was in the bridge and the AI slave's write strobe (article 15).
- **P2:** CPU tests for weight loading "are not yet written. Requires P1 fix first since they use the same CPU bus path."
- **P3:** a ResNet-50 end-to-end inference test is planned but not implemented.

That ordering is the pyramid in practice: a broken tier 0 blocks tier 3, and tier 5 is not attempted until the layers below are stable.

Reading the lower tiers again later showed two weaknesses:

1. **Non-fatal checks in the base.** Only the two golden tests can fail the run. Tier 0, the tier that exists to fail fast on bus bugs, uses `tb_check_u32`, which prints a FAIL line and lets the testcase report PASS (article 19).
2. **A tier that tests a register map that moved.** `tc_xai_aon_cfg` expects "AON REG1" at `0xA000_6000` with a default of `0x00DF_0000`, and the `tc_xai_nn_*_cfg` tests expect similar "ai_aon" fields. In the current `xai_vision_ahb_top`, slot 6 is the AI engine CSR map, and `+0x00` is CTRL with a reset value of 0. By the RTL, those expected values cannot match. Because the checks are non-fatal, the tests still end with PASS.

**Figure 3: How a weak base hides a moved map.**
```mermaid
flowchart TD
    A["tc_xai_aon_cfg expects AON REG1<br/>0x00DF_0000 at slot 6 +0x00"] --> B["Slot 6 today:<br/>AI engine CTRL, reset 0"]
    B --> C["Mismatch printed as<br/>CHECK ... FAIL"]
    C --> D{"Check fatal?"}
    D -- "no (current code)" --> E["Testcase returns<br/>RESULT TEST PASS"]
    D -- "yes" --> F["Run fails, map change<br/>noticed at tier 1"]
    E --> G["Higher tiers trusted<br/>on a base that was never checked"]
```

## What Changed

| Item | Before | Now / next |
|------|--------|------------|
| Order of work | | P1 (CSR on CPU path) fixed before P2 (weights via CPU) is written; P3 after both |
| Golden compare | | `tb_check_u64_fatal` in the two tier-3 tests; tier 5 still display only |
| Operand injection | TB force on `s_axis_*` | `REG_STREAM_DATA` through the core AXI master; force path only with `+XAI_S_AXIS_OPERAND` |
| Tier 0 and 1 checks | non-fatal | next: make them fatal, and update the "ai_aon" tests to the current map or retire them |
| E2E result | display only | next: a fixed-pattern frame with a known RESULT |

**Figure 4: The pyramid with its gates.**
```mermaid
flowchart BT
    L0["Tier 0: CSR smoke<br/>ai_engine_csr, vision_cfg"] --> L1["Tier 1: config<br/>aon_cfg, nn_*_cfg"]
    L1 --> L2["Tier 2: plumbing<br/>mipi_ai_stream, mux_switch, soft_reset"]
    L2 --> L3["Tier 3: golden compute<br/>ai_cpu_operand, nn_simple_cnn"]
    L3 --> L4["Tier 4: multi-source<br/>ai_xbar_feedback"]
    L4 --> L5["Tier 5: E2E<br/>vision_ai_e2e"]
    G0["Gate: directed and CPU mirror pass,<br/>fatal checks only"] -.-> L0
    G3["Gate: RESULT equals golden"] -.-> L3
    G5["Gate: known frame, known RESULT"] -.-> L5
```

## Repro / Checklist
From `ASIC_RTL/` of the archived tree (pass `XAI_PKG_ROOT` and `MIPI_CSI2_ROOT` explicitly after the archive move):

```bash
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_AI_ENGINE_CSR   SIM_PLUSARGS="+NO_VCD"
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN   SIM_PLUSARGS="+NO_VCD"
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_VISION_AI_E2E   SIM_PLUSARGS="+NO_VCD"
make xai-directed-regress                     # all 13, then the summary
```

- Run tiers bottom-up on a new branch; stop at the first failing tier.
- Tier 0 must be fast, have no engine start dependency, and use fatal checks.
- When a block's register map changes, grep every testcase for its old offsets and defaults.
- Every golden tier test needs a CPU firmware mirror, or a written reason why not.
- E2E needs deterministic input before it can gate anything; until then it is a demo, not a check.

## Lessons
1. Layers let you debug one thing at a time. Our own issue list encoded the order: P1 before P2 before P3.
2. The base tier must be the strictest. A non-fatal smoke test is a smoke detector with no battery.
3. Tests outlive register maps. A test that still expects the old layout and still passes is the worst kind.
4. Share the golden model between IP and SoC tests so "correct" has one definition.
5. E2E buys demo confidence only when its input and output are fixed.

## CTA
Draw your validation pyramid with one testcase name per tier. Then mark which tiers can actually fail a regression. If the bottom tier cannot, fix that before you add anything on top.
