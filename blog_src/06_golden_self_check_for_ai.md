# Golden Self-Check for AI Blocks: When the Accelerator Must Prove Its Math: My Experiences From The Past: Sweat To Register To Reality

**Category:** AI Accelerator Verification · **Level:** Intermediate · **Read time:** 8 min
**Related:** [03 False-pass testbench lessons](03-false-pass-testbench-lessons.html) · [04 Lane-aware MMIO helpers](04-lane-aware-mmio-helpers.html) · [10 ucode_loaded vs real ucode](10-ucode-loaded-vs-real-ucode.html) · [13 AI engine start sequence](13-ai-engine-start-sequence.html) · [21 CSR smoke to E2E golden](21-csr-smoke-to-e2e-golden.html)

## Hook
`STATUS.done = 1` tells you the engine stopped. It does not tell you it computed the right dot product.
On SoC64 we added a reference model to the SoC testbench and made the `RESULT` readback a hard `$fatal` on mismatch.
Then we found out the model was only true for one engine configuration.

## At a Glance
- **Problem:** AI tests that only wait for `done` prove plumbing, not arithmetic.
- **Root cause:** "done" is a control-path signal. Wrong operand count, wrong dispatch order, wrong lane on readback all still end in `done = 1`.
- **Fix:** a golden function in `tb_helpers.sv` that mirrors the engine's per-core MAC formula and its round-robin dispatch order. `tc_xai_nn_simple_cnn` compares the 64-bit result against it with `tb_check_u64_fatal`.
- **Result:** one fixed four-word vector, one hand-checkable expected value (2072, `0x818`, for the vector below), and a test that fails loudly if any part of the path is wrong.

## Context
The xAI behavioural AI engine sits in AHB slot 6 at `0xA000_6000` on the SoC64 simple-core SoC (archived tree `SoC64/Archive/Simple_RISCV_System`). The testbench (or the CPU) pushes 32-bit operand words through `STREAM_DATA (+0x38)`. Each word is dispatched to one core. Each core multiplies the four int8 bytes of the word against synthetic weights and accumulates. The sum across cores is read from `RESULT_LO (+0x14)` and `RESULT_HI (+0x18)`.

The full engine defaults to 8 clusters × 8 cores × 2048 MACs per core. For simulation, `asic_top.v` instantiates it with `XAI_AI_FAST_SIM`: 2 clusters × 2 cores × 8 MACs per core, and an AI FIFO depth of 8. `make ... XAI_VISION=1` sets that define. The golden model is written for this small configuration.

**Figure 1: Where the golden check sits (SoC slice).**

```mermaid
flowchart LR
    TB["tc_xai_nn_simple_cnn<br/>tb_xai_golden_accum_4words"] --> BUS["core AXI master<br/>axi_to_ahb_bridge"]
    BUS --> CSR["ai_engine_reg_map<br/>CTRL CFG0 STATUS<br/>RESULT_LO/HI STREAM_DATA"]
    CSR -->|"mmio_stream_push"| XB["ai_engine_crossbar<br/>rr_cluster"]
    XB --> C0["cluster 0<br/>rr_core: core 0, core 1"]
    XB --> C1["cluster 1<br/>rr_core: core 2, core 3"]
    C0 --> ACC["sum across cores"]
    C1 --> ACC
    ACC --> CSR
    CSR -->|"RESULT read"| TB
```

## How It Works

### The arithmetic the model mirrors
In `ai_engine_inter_core.v`, per accepted word, the core computes `cycle_sum` over `MACS_PER_CORE` steps. Step `i` uses activation byte `i % 4` and a weight that depends on the mode, the step and the core ID:
```verilog
if (cfg_mode[0]) begin
    w = $signed({4'd0, cfg_mode[3:0]}) + $signed(i[4:0]) + $signed(CORE_ID[4:0]) + 8'sd1;
end else begin
    w = 8'sd1 + $signed(i[2:0]) + $signed(CORE_ID[2:0]);
end
mul = act * w;
cycle_sum = cycle_sum + mul;
```
`tb_xai_model_cycle_sum(word, core_id, macs_per_core, mode)` in `tb_helpers.sv` is the same loop, line for line.

### The dispatch order
The top keeps an outer round-robin over clusters (`rr_cluster`, reset on start). Each cluster keeps an inner round-robin over its cores (`rr_core`). With 2 × 2, consecutive words land on core 0, core 2, core 1, core 3. The golden encodes that order explicitly:
```systemverilog
// RR dispatch: word0->core0, word1->core2, word2->core1, word3->core3 (2x2 clusters).
tb_xai_golden_accum_4words =
    tb_xai_model_cycle_sum(w0, 0, 8, mode) +
    tb_xai_model_cycle_sum(w1, 2, 8, mode) +
    tb_xai_model_cycle_sum(w2, 1, 8, mode) +
    tb_xai_model_cycle_sum(w3, 3, 8, mode);
```

### Worked example (mode = 1, 8 MACs per core)
With mode 1 the weight is `i + core + 2`. Each byte is used twice (steps k and k+4), so byte k of a word gets coefficient `2k + 2·core + 8`.

| Word | Core | Bytes (a0..a3) | Coefficients | Partial sum |
|---|---|---|---|---|
| 0x04030201 | 0 | 1, 2, 3, 4 | 8, 10, 12, 14 | 120 |
| 0x08070605 | 2 | 5, 6, 7, 8 | 12, 14, 16, 18 | 400 |
| 0x0C0B0A09 | 1 | 9, 10, 11, 12 | 10, 12, 14, 16 | 556 |
| 0x100F0E0D | 3 | 13, 14, 15, 16 | 14, 16, 18, 20 | 996 |
| **Total** | | | | **2072 (0x818)** |

These are derived from the model code, not copied from a simulation log. If someone swaps the dispatch order, the coefficients move between words and the total changes. That is the point: the expected value is sensitive to the thing you most want to check.

### The testcase flow (`tc_xai_nn_simple_cnn.svh`)

| Step | Call | Value | Meaning |
|---|---|---|---|
| 1 | `xai_ai_csr_write(CTRL, ...)` | `0x3` | enable + irq_en |
| 2 | `xai_ai_wait_ucode_loaded()` | STATUS bit 3 | microcode ready |
| 3 | `xai_ai_csr_write(CFG0, ...)` | `0x0100_0401` | mode 1, vector_len 4 (bits 23:8), input_sel 1 = CPU (bits 25:24) |
| 4 | `xai_ai_csr_write(CTRL, ...)` | `0x7` | start (bit 2) |
| 5 | `tb_xai_push_cpu_operand` × 4 | the four words above | `STREAM_DATA` via the core AXI master |
| 6 | `xai_ai_wait_done()` | STATUS bit 1 | fatal on timeout, prints busy/done/ucode/ovf |
| 7 | `xai_ai_read_result64` + `tb_check_u64_fatal` | golden | `$fatal` on mismatch, prints `exp=` and `got=` |
| 8 | `xai_ai_csr_write(CTRL, ...)` | `0x303` | clear done and overflow |

The IP-level original is `AXI_AI_Engine/testcases/tc_simple_cnn_golden.vh`, run on `tb_top.v` with the same 2 × 2 × 8 configuration. The SoC testcase is a port of it, not a rewrite.

**Figure 2: One golden run, end to end.**

```mermaid
sequenceDiagram
    participant TC as tc_xai_nn_simple_cnn
    participant G as golden function
    participant H as xai_ai helpers
    participant AI as AI engine
    TC->>G: tb_xai_golden_accum_4words(w0..w3, mode 1)
    G-->>TC: expected = 0x818
    TC->>H: CTRL = 0x3 then wait ucode_loaded
    TC->>H: CFG0 = 0x0100_0401 then CTRL = 0x7
    TC->>H: push w0, w1, w2, w3 to STREAM_DATA
    H->>AI: four MMIO writes
    AI->>AI: dispatch to core 0, 2, 1, 3 and accumulate
    TC->>H: wait STATUS.done
    TC->>H: read RESULT_LO and RESULT_HI
    H-->>TC: observed 64-bit result
    TC->>TC: tb_check_u64_fatal(observed, expected)
```

## Failure / Debug Story
The clearest lesson came from comparing two tests that both "pass".

`tc_xai_vision_ai_e2e.svh` drives a camera frame through MIPI, ISP and the tensor packer into the AI engine, starts a run and waits for `done`. It then prints `RESULT_LO`, `RESULT_HI` and `SAMPLES` with `$display`. There is no compare. It proves the pipeline completes. It cannot tell a right answer from a wrong one.

`tc_xai_nn_simple_cnn.svh` uses four fixed words and a model, and fails hard on any mismatch. Any of these breaks it, while all of them still end in `done = 1`:
- an operand pushed on the wrong AXI lane (see article 04), so the engine sees a different word or none;
- a change to the round-robin order, which moves words to different cores and therefore different weights;
- a readback that takes the wrong lane of `RESULT_LO`;
- fewer pushed words than the programmed `vector_len`.

The second lesson was about the model's scope. The golden hard-codes 8 MACs per core and the 0, 2, 1, 3 order. Both are true only with `XAI_AI_FAST_SIM`. The full-size default (8 × 8 × 2048) has a different dispatch order and a different MAC count, so the same expected value would be wrong there. A golden is a contract with one configuration; that configuration has to be written next to it.

The SoC port is still softer than the IP test in two places. The IP test makes `SAMPLES != 4` fatal. The SoC test only fatals if `SAMPLES` reads exactly 4 and otherwise prints `[TB][INFO]`. It also prints a `[TB][WARN]` instead of failing if the overflow bit is set after a matching result. Both are noted here as open tightening work, not as passes.

**Figure 3: Why done alone is not a check.**

```mermaid
flowchart TD
    A["Run ends with STATUS.done = 1"] --> B{"Result compared to a model?"}
    B -->|"No (vision_ai_e2e)"| C["Pass on completion<br/>wrong lane, wrong order,<br/>short vector all pass"]
    B -->|"Yes (nn_simple_cnn)"| D{"observed == expected?"}
    D -->|"Yes"| E["Pass: path and math agree"]
    D -->|"No"| F["$fatal with exp and got in hex"]
    F --> G{"Which part moved?"}
    G --> G1["Operand lane: check MMIO trace strobes"]
    G --> G2["Dispatch order: check core IDs in model"]
    G --> G3["Readback lane: check RESULT_LO addr bit 2"]
    G --> G4["Config: is XAI_AI_FAST_SIM on?"]
```

## What Changed

| Area | Before | After |
|---|---|---|
| Pass criterion | `done = 1` | `tb_check_u64_fatal("AI RESULT golden", observed, expected)` |
| Reference | None at SoC level | `tb_xai_model_cycle_sum` + `tb_xai_golden_accum_4words` in `tb_helpers.sv` |
| Dispatch order | Implicit | Written in the golden (0, 2, 1, 3) with a comment |
| Operand path | Force on `s_axis` | `STREAM_DATA` through the core AXI master (force kept only behind `+XAI_S_AXIS_OPERAND`) |
| Readback | Raw 64-bit reads | `xai_ai_read_result64` with lane selection |
| Config | Assumed | Golden valid for `XAI_AI_FAST_SIM` (2 × 2 × 8), set by `XAI_VISION=1` |
| Origin | — | Ported from IP `tc_simple_cnn_golden.vh` |

**Figure 4: Two tiers, one model.**

```mermaid
flowchart LR
    subgraph IP["IP level: AXI_AI_Engine/tb"]
        I1["tb_top.v<br/>2 x 2 x 8"] --> I2["tc_simple_cnn_golden.vh<br/>model_cycle_sum"]
        I2 --> I3["fatal on SAMPLES and RESULT"]
    end
    subgraph SOC["SoC level: ASIC_Simulation"]
        S1["asic_top.v<br/>XAI_AI_FAST_SIM 2 x 2 x 8"] --> S2["tc_xai_nn_simple_cnn.svh<br/>tb_xai_golden_accum_4words"]
        S2 --> S3["fatal on RESULT<br/>SAMPLES and overflow soft"]
    end
    RTL["ai_engine_inter_core.v<br/>MAC formula"] -.->|"mirrored by"| I2
    RTL -.->|"mirrored by"| S2
    I2 -->|"ported to"| S2
```

## Repro / Checklist
From `SoC64/Archive/Simple_RISCV_System/ASIC_RTL` (MSYS2 MINGW64 on Windows):
```bash
make simulate-directed-only TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN XAI_VISION=1 SIM_PLUSARGS="+NO_VCD"
# with the MMIO trace, to confirm four STREAM_DATA writes landed
make simulate-directed-only TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN XAI_VISION=1 SIM_PLUSARGS="+NO_VCD +VERBOSE_MMIO"
```
- [ ] Compute the expected value before writing the testcase, and write the arithmetic down (the table above takes five minutes).
- [ ] Choose operands so that a change in dispatch order changes the answer.
- [ ] Record the engine configuration the golden assumes, next to the golden.
- [ ] Keep "engine runs" tests and "engine is correct" tests separate, and name them so.
- [ ] On mismatch, print both values in hex.
- [ ] Make secondary checks (sample count, overflow) fatal once they are stable.
- [ ] Mirror the RTL formula in the model by reading the RTL, then review both together when either changes.

## Lessons
1. `done` is a control signal. Correctness needs a data compare.
2. A good golden vector is sensitive to the bug you fear most. Here, distinct bytes per word and per-core weights make the dispatch order visible in the total.
3. Small configurations make goldens hand-checkable. 2 × 2 × 8 gives a number you can verify on paper.
4. A golden is tied to a configuration. Put the configuration in the comment and in the build flag.
5. Port the IP-level golden test to the SoC instead of writing a new one. The SoC version then tests the integration, not a fresh guess.
6. An end-to-end test without a compare is a smoke test. Call it that.
7. Soft checks (`[INFO]`, `[WARN]`) are debt. Track them until they become fatal.

## CTA
Pick one fixed operand vector for your accelerator. Work out the expected result by hand. Make a mismatch fatal. Only then start tuning performance.
