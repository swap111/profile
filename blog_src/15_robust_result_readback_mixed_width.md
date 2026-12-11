# Robust Result Readback on Mixed-Width Buses: My Experiences From The Past: Sweat To Register To Reality

**Category:** SoC Integration / CSR Verification · **Level:** Advanced · **Read time:** 9 min
**Related:** [02 AXI-AHB lane bug](02-axi-ahb-lane-bug-debug.html) · [04 Lane-aware MMIO helpers](04-lane-aware-mmio-helpers.html) · [18 Status register truthiness](18-status-register-truthiness.html) · [19 Verification helper design](19-verification-helper-task-design.html) · [22 RTL vs TB vs bridge triage](22-rtl-vs-tb-vs-bridge-triage.html)

## Hook
Our testbench has a function with this line in it: `if (lo_w == 32'h0000_040a && hi_w != 32'h0)`.
`0x0000_040A` is not a random value. Bit for bit, it is what the AI engine's STATUS register reads after a four-word run. When the low half of a 64-bit result looks like a status register, the bug is in the bus path, not the math.

## At a Glance
- **Problem:** a 64-bit RESULT lives in two 32-bit CSRs behind a 64-bit AXI to 32-bit AHB bridge. Reading it "as 64 bits" gives wrong or misleading values.
- **Root cause:** each AXI read returns one 32-bit word in one lane, chosen by `addr[2]`. Before May 2026 the bridge always put read data in the low lane and ignored `wstrb` on writes.
- **Fix:** the bridge now places read data by `addr[2]` and rebuilds the write lane from `wstrb`. The TB reads LO and HI separately and extracts each lane with `tb_axi_rdata_word32`.
- **Result:** the golden CNN test compares a properly assembled 64-bit RESULT and fails with `$fatal` on mismatch. One workaround filter is still in the code and should be removed.

## Context
The xAI behavioural AI engine sits on AHB slot 6 (`0xA000_6000`) of the archived SoC64-M SoC (`asic_top`, archived 23 Sep 2026). The CPU and the directed TB both reach it through the same path: 64-bit AXI, AXI slot 15 (the AHB aperture `0xA000_0000`–`0xA000_FFFF`), `axi_to_ahb_bridge`, then `ahb_interconnect_16`.

**Figure 1: Where RESULT lives.**
```mermaid
flowchart LR
    CPU["simple_riscv_core<br/>64-bit AXI master"] --> MUX["axi_mux_2m1s<br/>CPU priority over DMA"]
    TBM["Directed TB<br/>axi_lite_master_* forces core_*"] -.-> MUX
    MUX --> XBAR["axi_interconnect<br/>16 slots"]
    XBAR -->|"slot 15<br/>0xA000_0000"| BR["axi_to_ahb_bridge<br/>64-bit AXI to 32-bit AHB"]
    BR --> AHB["ahb_interconnect_16<br/>4 KiB per slot"]
    AHB -->|"slot 5"| VIS["Vision pipeline CSR<br/>0xA000_5000"]
    AHB -->|"slot 6"| AIC["ahb_lite_ai_ctrl"]
    AIC --> RM["ai_engine_reg_map<br/>RESULT_LO 0x14, RESULT_HI 0x18"]
```

## How It Works
The register map (`AXI_AI_Engine/rtl/ai_engine_reg_map.v`) is 32 bits wide. The 64-bit AXI beat carries one of those words, and `addr[2]` decides which half.

| Offset | Register | `addr[2]` | AXI lane that carries it | Content |
|--------|----------|-----------|--------------------------|---------|
| `0x10` | STATUS | 0 | `rdata[31:0]` | `{samples[23:0], 4'b0, ucode_loaded, overflow, done, busy}` |
| `0x14` | RESULT_LO | 1 | `rdata[63:32]` | `status_result[31:0]` |
| `0x18` | RESULT_HI | 0 | `rdata[31:0]` | `status_result[63:32]` |
| `0x1C` | SAMPLES | 1 | `rdata[63:32]` | samples consumed |

Read the table twice. RESULT_**LO** arrives in the **upper** lane and RESULT_**HI** in the **lower** lane. Any code that writes `rd_data[31:0]` for both is wrong for one of them.

The bridge (`ASIC_RTL/src/axi_to_ahb_bridge.sv`) does one AHB word transfer per AXI beat:

```systemverilog
// Upper AHB word when only high strobes are set (SW/SH/SB at +4..+7).
wire wr_upper = (|wstrb_q[(AXI_DATA_WIDTH/8)-1:AHB_DATA_WIDTH/8]) &&
                !(|wstrb_q[(AHB_DATA_WIDTH/8)-1:0]);
// Read lane: place 32-bit hrdata in upper/lower half of 64-bit axi_rdata.
wire rd_upper = addr_q[2];
```

The TB side lives in `ASIC_Simulation/tb/tb_helpers.sv`:

```systemverilog
function automatic logic [31:0] tb_axi_rdata_word32(input logic [63:0] addr,
                                                    input logic [63:0] rdata);
  if (addr[2]) tb_axi_rdata_word32 = rdata[63:32];
  else         tb_axi_rdata_word32 = rdata[31:0];
endfunction

function automatic logic [63:0] tb_xai_assemble_result64(input logic [63:0] rd_lo,
                                                         input logic [63:0] rd_hi);
  ...
  lo_w = tb_axi_rdata_word32(TB_XAI_AI_REG_RESULT_LO, rd_lo);
  hi_w = tb_axi_rdata_word32(TB_XAI_AI_REG_RESULT_HI, rd_hi);
  tb_xai_assemble_result64 = {hi_w, lo_w};
  // When addr[2] lane mux returns STATUS junk on LO, prefer the HI-beat word.
  if (lo_w == 32'h0000_040a && hi_w != 32'h0)
    tb_xai_assemble_result64 = {32'h0, hi_w};
endfunction
```

`xai_ai_read_result64` issues two separate AXI reads (LO, then HI), checks both responses are OKAY, and calls the assembly function.

**Figure 2: Two reads, two lanes, one value.**
```mermaid
sequenceDiagram
    participant T as TB or CPU
    participant B as axi_to_ahb_bridge
    participant S as ahb_lite_ai_ctrl
    T->>B: AR addr 0xA000_6014
    B->>S: AHB read haddr 0x14
    S-->>B: hrdata = RESULT bits 31..0
    B-->>T: rdata 63..32 = word, 31..0 = 0
    T->>B: AR addr 0xA000_6018
    B->>S: AHB read haddr 0x18
    S-->>B: hrdata = RESULT bits 63..32
    B-->>T: rdata 31..0 = word, 63..32 = 0
    T->>T: lane extract by addr bit 2, then concat HI and LO
```

## Failure / Debug Story
The CPU path came first. In May 2026 `INTEGRATION.md` recorded issue P1: the `xai_ai_engine_csr` CPU test read back `0x00000000` for CSRs it had just written, while the directed test passed. The fix commit (26 May 2026) names two causes:

1. The bridge ignored `wstrb`. The core sends a bus-aligned `awaddr` with `wstrb=0xF0` for a 32-bit store at +4, so the bridge wrote the wrong word with the wrong data. On reads it always put `hrdata` in `rdata[31:0]`.
2. In `ahb_lite_ai_ctrl.v`, `reg_wr_strb` was combinational from `hsize`. It collapsed to byte-only when the bus went idle, so only byte 0 of each CSR was written.

After that fix, lane placement follows `addr[2]`. The junk filter for `0x0000_040A` is still in `tb_xai_assemble_result64`. Decode the value against the STATUS layout and you can see where it came from:

**Figure 3: Why 0x0000_040A means "you read STATUS".**
```mermaid
flowchart LR
    V["0x0000_040A"] --> B0["bit 0 busy = 0"]
    V --> B1["bit 1 done = 1"]
    V --> B2["bit 2 overflow = 0"]
    V --> B3["bit 3 ucode_loaded = 1"]
    V --> S["bits 31..8 samples = 0x04"]
    S --> C["Four operands consumed:<br/>exactly the golden CNN run"]
    B1 --> C
    B3 --> C
    C --> D["A STATUS word in the RESULT_LO slot<br/>means the address or lane was wrong"]
```

Two things in the current code are worth knowing:

- The filter can misfire. A genuine RESULT whose low word is `0x0000_040A` with a non-zero high word would be rewritten to `{0, hi}`. A symptom filter in a golden path is a latent false result.
- `tc_xai_vision_ai_e2e.svh` still displays `rd_data[31:0]` for both `+0x14` and `+0x18`. By the table above, the RESULT_LO display reads the empty lane. That test only prints the value (the frame data is not a fixed golden), so nothing fails, which is exactly why it went unnoticed.

## What Changed

| Area | Before (pre 26 May 2026) | After |
|------|--------------------------|-------|
| Bridge write lane | `wstrb` ignored, low word always used | `wr_upper` from `wstrb_q`, `ahb_haddr[2] = wr_upper` |
| Bridge read lane | `hrdata` always in `rdata[31:0]` | `hrdata` placed by `addr_q[2]` |
| AI slave write strobe | combinational from `hsize`, collapsed on idle | registered with the write phase |
| TB CSR access | raw `rd_data` slices in testcases | `xai_ai_csr_read` / `tb_axi_rdata_word32` |
| Golden check | display only | `tb_check_u64_fatal("AI RESULT golden", ...)` in `tc_xai_nn_simple_cnn` |
| Still open | | remove the `0x040A` filter, fix the E2E display lanes |

**Figure 4: Readback rule as a flow.**
```mermaid
flowchart TD
    A["Need a 64-bit value from two 32-bit CSRs"] --> B["Read LO address alone"]
    B --> C["Read HI address alone"]
    C --> D["Check both responses OKAY"]
    D --> E["Extract each word by its own addr bit 2"]
    E --> F["Concat HI and LO"]
    F --> G{"Golden known?"}
    G -- yes --> H["tb_check_u64_fatal"]
    G -- no --> I["Display both words with their offsets"]
    E -.->|"never"| X["One 64-bit load or one rdata slice for both"]
```

Firmware follows the same rule. `software/drivers/test_api_methods_common.h` defines `mmio32_read`/`mmio32_write` as 32-bit volatile accesses, and its comment warns that 8-byte stores break writes to offsets +4/+8 unless the slave decodes `wstrb` lanes. The bridge comment adds the matching read-side warning: a full-width access maps to a single AHB word in the low lane, so one 64-bit load at `+0x10` returns STATUS and nothing else.

## Repro / Checklist
From `ASIC_RTL/` of the archived tree:

```bash
# Golden CNN result through the full bus path (fatal on mismatch)
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN SIM_PLUSARGS="+NO_VCD +VERBOSE_MMIO"

# CPU mirror of the CSR test (stages firmware, runs 20M cycles, writes the summary)
make xai-cpu-regress XAI_VISION_REGRESS_TESTS=xai_ai_engine_csr
```

Note: after the tree moved under `SoC64/Archive/`, the default `XAI_PKG_ROOT` (`../../IP/xAI_VISION_Behavioural`) no longer resolves. Pass `XAI_PKG_ROOT=<repo>/SoC64/IP/xAI_VISION_Behavioural` and `MIPI_CSI2_ROOT` explicitly.

- Build a lane table for every mixed-width aperture: offset, `addr[2]`, lane. Put it in the integration doc.
- Never take one `rd_data[31:0]` slice for two registers whose `addr[2]` differ.
- Read LO and HI as two transactions; do not let firmware merge them into one 64-bit load.
- If a result word decodes cleanly as a status register, suspect the address or lane before the datapath.
- Do not leave value-based junk filters in golden paths. Fix the bus and delete the filter.

## Lessons
1. Mixed-width readback is a function, not a cast. Write it once and use it everywhere.
2. Lane order is not register order. On this map RESULT_LO is the upper lane.
3. A "plausible" wrong value is worse than zero. Decode suspicious values against the register map.
4. Display-only checks rot. If the value matters, compare it; if it does not, say so in the log.
5. Workarounds belong in a tracked issue with an exit condition, not in a helper that every test calls.

## CTA
Pick one 64-bit counter or result in your design that is split across two 32-bit registers. Write down which AXI lane each half arrives in. If the answer surprised anyone on the team, add a directed test that reads each half alone and checks it.
