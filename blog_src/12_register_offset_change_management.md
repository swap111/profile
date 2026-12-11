# Register Offset Change Management: Keeping SW, TB, and Docs Aligned: My Experiences From The Past: Sweat To Register To Reality

**Category:** CSR Design / HW-SW Interface · **Level:** Intermediate · **Read time:** 8 min
**Related:** [04 Lane-aware MMIO helpers](04-lane-aware-mmio-helpers.html) · [02 AXI-AHB lane bug](02-axi-ahb-lane-bug-debug.html) · [18 Status register truthiness](18-status-register-truthiness.html) · [26 Observability CSR design](26-observability-csr-design.html) · [27 Adding a stream data register safely](27-adding-stream-data-register-safely.html) · 104 Vision pipeline CSR map · 125 port_soc64 testcases script

## Hook
Our AI engine has one register map in RTL, and I count six hand-written copies of it. They live in the integration doc, two testbenches, two firmware headers and a QEMU model.
When `STREAM_DATA` (`+0x38`) was added, the RTL, the testbench and the tests changed in one commit. The doc and the firmware header never got it. Nothing failed, which is exactly the problem.

## At a Glance
- **Problem:** register offsets copied by hand into docs, TB localparams, C headers and an emulator model drift apart without any test failing.
- **Root cause:** no single source of truth. Each copy covers only the offsets its author needed when it was written.
- **What we found:** `ai_engine_reg_map.v` decodes `0x00`–`0x38`. `INTEGRATION.md`'s table stops at `0x20`, and its hierarchy note says "0x00-0x34". Neither firmware header defines `STREAM_DATA`. Ten of the thirteen xAI directed tests in the CVA6-based tree write raw `ai_base + 64'hNN` offsets.
- **Fix (process):** one change touches every mirror, a CSR smoke reads every decoded offset and rejects the decoder's `0xDEAD_BEEF` default, and the end goal is generating the headers from one source.

## Context
The xAI AI engine CSR block sits on AHB slot 6 at `0xA000_6000`, behind the 64-to-32 AXI-to-AHB bridge. The CPU, the directed testbench, the emulator and the people writing firmware all need the same offsets.

**Figure 1: One RTL register map, six hand-maintained mirrors.**

```mermaid
flowchart LR
  RTL["ai_engine_reg_map.v<br/>decodes 0x00 to 0x38"] --> DOC["INTEGRATION.md<br/>table 0x00 to 0x20"]
  RTL --> TB1["Archived TB tb_helpers.sv<br/>TB_XAI_AI_REG_*"]
  RTL --> TB2["CVA6 TB tb_helpers.sv<br/>TB_XAI_AI_REG_*"]
  RTL --> FW1["test_api_methods_common.h<br/>AI_REG_* 0x00 to 0x20"]
  RTL --> FW2["cva6_soc_test_api.h<br/>AI_REG_* subset"]
  RTL --> QEMU["soc64_regs_cnn_accel.h<br/>QEMU model"]
  TC["Directed tests<br/>ai_base + raw offsets"] -. "bypass the localparams" .-> RTL
```

## How It Works
The RTL decoder is the only complete list. An unknown read address returns `0xDEAD_BEEF`. Writes to unmapped or read-only offsets are silently ignored.

| Offset | Register | Added | INTEGRATION.md table | TB `TB_XAI_AI_REG_*` | FW `test_api_methods_common.h` | FW `cva6_soc_test_api.h` | QEMU header |
|--------|----------|-------|----|----|----|----|----|
| `0x00` | CTRL | initial | yes | yes | yes | yes | yes |
| `0x04` | CFG0 | initial | yes | yes | yes | yes | yes |
| `0x08` | TARGET | initial | yes | yes | yes | no | yes |
| `0x10` | STATUS | initial | yes | yes | yes | yes | yes |
| `0x14` / `0x18` | RESULT_LO / HI | initial | yes | yes | yes | yes | yes |
| `0x1C` | SAMPLES | initial | yes | yes | yes | yes | yes |
| `0x20` | HW_CAP | initial | yes | no | yes | no | no |
| `0x24`–`0x34` | CONV_CFG, LAYER_CFG, WEIGHT_CTRL, WEIGHT_DATA, LAYER_STATUS | 2026-05-25 | changelog only | no | no | no | no |
| `0x38` | STREAM_DATA | 2026-05-28 | no | yes | no | no | yes |

None of the gaps broke a test, and each has a local reason. No CPU test uses the layer CSRs yet, and `HW_CAP` is only read for display. But the `STREAM_DATA` gap has a visible consequence. The archived CPU test `test_xai_ai_cpu_operand.c` still says:

```c
/* NOTE: actual s_axis data push is directed-TB only;
   CPU test verifies CSR configuration is correct. */
```

That comment predates the MMIO stream register. Since the firmware header never learned `0x38`, no CPU test pushes operands. So no CPU test can run the engine end to end against a golden value.

The directed side has its own drift risk. The TB defines named localparams:

```systemverilog
localparam logic [63:0] TB_XAI_AI_BASE = 64'hA000_6000;
localparam logic [63:0] TB_XAI_AI_REG_CFG0        = TB_XAI_AI_BASE + 64'h04;
localparam logic [63:0] TB_XAI_AI_REG_STREAM_DATA = TB_XAI_AI_BASE + 64'h38;
```

But most xAI tests compute addresses inline, as in `xai_ai_csr_write(ai_base + 64'h04, 32'h0000_8001)`. When the tests were ported to the CVA6 map, `port_soc64_testcases.py` rewrote the base literal `64'hA000_6000` to `tb_ahb_slot_base(6)`. The offsets stayed raw. A base move is easy to automate. An offset move is invisible to the same script.

**Figure 2: The AI engine CSR window, grouped by when each register arrived.**

```mermaid
flowchart TB
  subgraph G1["Initial map"]
    R00["0x00 CTRL"] --- R04["0x04 CFG0"] --- R08["0x08 TARGET"]
    R10["0x10 STATUS"] --- R14["0x14 RESULT_LO"] --- R18["0x18 RESULT_HI"]
    R1C["0x1C SAMPLES"] --- R20["0x20 HW_CAP"]
  end
  subgraph G2["2026-05-25 upgrade"]
    R24["0x24 CONV_CFG"] --- R28["0x28 LAYER_CFG"] --- R2C["0x2C WEIGHT_CTRL"]
    R30["0x30 WEIGHT_DATA"] --- R34["0x34 LAYER_STATUS"]
  end
  subgraph G3["2026-05-28"]
    R38["0x38 STREAM_DATA<br/>write pushes one operand"]
  end
  HOLE["0x0C and above 0x38<br/>read 0xDEAD_BEEF, writes ignored"]
  G1 --> G2 --> G3
  G3 -.-> HOLE
```

## Failure / Debug Story
There was no dramatic failure, and that is the point. An earlier version of this article told a story about the 120 TOPS upgrade moving a register under an old testcase. The repo does not support it. The 2026-05-25 upgrade appended `0x24`–`0x34` without moving anything, and the doc records "All 12 existing testcases continue to pass. No CSR, port, or testbench breakage."

The real drift is quieter. It shows up when you line the mirrors up next to each other:

1. **2026-05-25:** the 120 TOPS upgrade adds `0x24`–`0x34`. `INTEGRATION.md` gets a changelog line but no rows in the register table, and its hierarchy note says "0x00-0x34 CSR decode". That is the last commit to the doc.
2. **2026-05-28:** `REG_STREAM_DATA` at `0x38` lands in `ai_engine_reg_map.v`, together with `TB_XAI_AI_REG_STREAM_DATA` in the TB and updated xAI testcases. The doc and the firmware header are not in the commit.
3. **2026-06-19:** the QEMU CNN accelerator scaffold adds `SOC64_AI_REG_STREAM_DATA 0x38u`. So the emulator knows a register the firmware header does not.
4. **Later:** the CVA6 port carries the firmware subset forward into `cva6_soc_test_api.h`, which drops `TARGET` as well.

Why did nothing fail? Every consumer only used the offsets it already knew. The decoder ignores writes to unknown offsets, and the CSR smoke test reads only CTRL, CFG0, TARGET, HW_CAP and STATUS. A firmware engineer who trusted the integration doc would not know the stream register exists. If they guessed a wrong offset for it, the write would vanish and the run would time out waiting for operands.

**Figure 3: How a new register reached some mirrors and not others.**

```mermaid
sequenceDiagram
  participant RTL as ai_engine_reg_map.v
  participant TB as tb_helpers.sv
  participant DOC as INTEGRATION.md
  participant FW as Firmware headers
  participant EMU as QEMU header
  Note over RTL,DOC: 2026-05-25 upgrade adds 0x24 to 0x34
  RTL->>DOC: changelog line only, table stops at 0x20
  Note over RTL,TB: 2026-05-28 STREAM_DATA at 0x38
  RTL->>TB: TB_XAI_AI_REG_STREAM_DATA added in same commit
  RTL--xDOC: not updated
  RTL--xFW: not updated
  Note over EMU: 2026-06-19 QEMU scaffold
  EMU->>EMU: SOC64_AI_REG_STREAM_DATA 0x38 defined
  Note over FW: CPU tests still cannot push operands
```

## What Changed

| Practice | What the repo shows | Rule going forward |
|----------|--------|---------------------------|
| Adding a register | Edit RTL plus whichever consumer you need | One change updates RTL, doc table, both TB localparam sets, both C headers and the QEMU header |
| Doc | Changelog line enough | The register table is the contract; a changelog line does not replace a row |
| Testcase bodies | `ai_base + 64'h04` inline | Named localparams (`TB_XAI_AI_REG_CFG0`) only |
| CSR smoke | Reads 5 registers | Reads every decoded offset; fails on `0xDEAD_BEEF` for a documented one |
| Porting | Script rewrites base literals | Script plus a grep gate for raw offsets |
| Stale comments | "s_axis push is directed-TB only" | Removed when the capability changes |

**Figure 4: Register change flow we want: one source, generated mirrors, one gate.**

```mermaid
flowchart TD
  A["Edit register source<br/>(one table: name, offset, fields, access)"] --> B["Generate RTL decode constants"]
  A --> C["Generate TB localparams"]
  A --> D["Generate C headers<br/>bare-metal and QEMU"]
  A --> E["Generate doc table"]
  B --> F["CSR smoke: read every offset<br/>reject 0xDEAD_BEEF"]
  C --> F
  D --> G["CPU CSR test"]
  F --> H{"Raw offsets in testcase bodies?"}
  G --> H
  H -- "yes" --> X["Fail the gate"]
  H -- "no" --> M["Merge"]
```

## Repro / Checklist
Find the drift yourself, from `SoC64/` in the repo:

```bash
# What the RTL decodes
grep -n "localparam .*REG_" IP/xAI_VISION_Behavioural/AXI_AI_Engine/rtl/ai_engine_reg_map.v
# What each mirror knows
grep -n "TB_XAI_AI_REG_" Advanced_RISCV_System/soc/tb/tb_helpers.sv
grep -n "AI_REG_" Advanced_RISCV_System/soc/software/include/cva6_soc_test_api.h
grep -n "SOC64_AI_REG_" QEMU/peripherals/include/soc64_regs_cnn_accel.h
# Raw offsets in testcase bodies
grep -rln "ai_base + 64'h" Advanced_RISCV_System/soc/testcases/directed
```

Then run the CSR smoke and the canonical run, from `SoC64/Advanced_RISCV_System/soc`:

```bash
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_AI_ENGINE_CSR
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN
```

- [ ] Every offset the RTL decodes appears in every mirror, or is marked "not exposed" on purpose.
- [ ] The doc's hierarchy notes ("0x00-0x34 CSR decode") match the decoder.
- [ ] Testcase bodies use named localparams only.
- [ ] The CSR smoke reads every offset and treats the decoder's default value as a failure.
- [ ] A new write-only register (like `STREAM_DATA`) gets a functional test, because reading it back proves nothing (it reads 0).

## Lessons
1. **Count your mirrors.** We thought there were three. There are seven files that carry these offsets, counting the RTL.
2. **Appending is safe for old code and dangerous for new code.** Nothing broke when `0x24`–`0x38` arrived. New consumers simply never learned about them.
3. **Silent decoders hide drift.** Ignored writes and a fixed `0xDEAD_BEEF` read let wrong offsets look like quiet hardware. Make the smoke test look for the default value.
4. **A changelog line is not a register table.** Readers go to the table.
5. **Base remaps automate well; offset drift does not.** The port script fixed every `0xA000_6000`, and not one `+ 64'h04`.
6. **Stale comments are part of the map.** "Directed-TB only" kept a capability hidden from CPU tests for months.

## CTA
Grep your repo for your accelerator's base address and its register names. Count how many files define offsets for it. If it is more than one, pick the source of truth this week and generate the rest from it (PeakRDL, reggen or a shared CSV all work).
