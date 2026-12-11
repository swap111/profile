# Adding STREAM_DATA Register Safely: MMIO Operand Path: My Experiences From The Past: Sweat To Register To Reality

**Category:** SoC Integration / CSR Design · **Level:** Advanced · **Read time:** 9 min
**Related:** [02 AXI-AHB lane bug](02-axi-ahb-lane-bug-debug.html) · [04 Lane-aware MMIO helpers](04-lane-aware-mmio-helpers.html) · [08 MMIO vs forced signal injection](08-mmio-vs-forced-signal-injection.html) · [12 Register offset change management](12-register-offset-change-management.html) · [13 AI engine start sequence](13-ai-engine-start-sequence.html) · [29 Force hook to real path](29-force-hook-to-real-path-migration.html)

## Hook
Forcing `s_axis_tvalid` proved the AI engine could compute. It did not prove firmware could feed it.
`REG_STREAM_DATA` at `+0x38` closed that gap. The RTL change was a few lines. Getting the register to every place that needed to know about it was the real work, and an audit today shows two of those places still don't.

## At a Glance
- **Problem:** the CPU had no software-visible way to push operands into the AI engine FIFO. Tests used a hierarchical `force` on the AXI-Stream port.
- **Mechanism:** a write to `0x38` pulses `mmio_stream_push`. The engine top parks the word in a one-entry hold register and releases it into the 16-deep operand FIFO when `input_sel == 1`, the engine is enabled and the FIFO is not full.
- **Surprises:** `+0x38` has `addr[2] = 1`, so it needs the upper AXI lane (`wstrb = 8'hF0`). A second write while the hold is full is dropped silently. The TB waits 16 clocks after each push.
- **Result:** `tc_xai_nn_simple_cnn` and `tc_xai_ai_cpu_operand` push four words through `0x38` and match the golden model. The integration doc and the SoC firmware header still stop at `0x20`.

## Context
The behavioural xAI AI engine sits on AHB slot 6 (`0xA000_6000`) of the SoC64-M SoC (simple RV64I core, archived 23 Sep 2026; the CVA6 tree carries the same helpers). CPU stores reach it over 64-bit AXI, through the slot-15 AHB aperture and `axi_to_ahb_bridge`, into `ahb_lite_ai_ctrl` and `ai_engine_reg_map`.

The engine has a three-way operand mux selected by `CFG0[25:24]`: vision (`0`), CPU (`1`), internal feedback (`2`). Before `0x38`, the only CPU source was the `s_axis_*` port, and nothing on the SoC drove it. The TB forced it.

**Figure 1: Where STREAM_DATA lives.**
```mermaid
flowchart LR
    CPU["RV64 core<br/>64-bit AXI master"] --> XBAR["axi_interconnect<br/>slot 15 = 0xA000_0000"]
    XBAR --> BR["axi_to_ahb_bridge<br/>64-bit AXI to 32-bit AHB"]
    BR --> AHB["ahb_interconnect_16"]
    AHB -->|"slot 6<br/>0xA000_6000"| CTRL["ahb_lite_ai_ctrl"]
    CTRL --> RM["ai_engine_reg_map<br/>REG_STREAM_DATA 0x38"]
    RM -->|"mmio_stream_push<br/>mmio_stream_wdata"| HOLD["mmio_hold_valid<br/>mmio_hold_data"]
    HOLD --> MUX["Operand mux<br/>CFG0 input_sel"]
    AXIS["s_axis_t* port<br/>(TB force only)"] -.-> MUX
    VIS["Vision ai_opmem bus"] --> MUX
    FB["Feedback hold"] --> MUX
    MUX --> FIFO["Operand FIFO<br/>16 deep"]
```

## How It Works
The register map decodes `0x38` as write-only. Reads return zero.

```verilog
// AXI_AI_Engine/rtl/ai_engine_reg_map.v
localparam [AXI_ADDR_WIDTH-1:0] REG_STREAM_DATA  = 8'h38;
...
REG_STREAM_DATA: begin
    mmio_stream_push  <= 1'b1;
    mmio_stream_wdata <= wr_data;
end
```

The engine top holds one word until the selected source can push it:

```verilog
// AXI_AI_Engine/rtl/axi_ai_engine_top.v
if (mmio_stream_push && !mmio_hold_valid) begin
    mmio_hold_valid <= 1'b1;
    mmio_hold_data  <= mmio_stream_wdata;
end else if (mmio_cpu_push) begin
    mmio_hold_valid <= 1'b0;
end
...
assign mmio_cpu_valid = mmio_hold_valid && (cfg_input_sel == 2'd1) && cfg_engine_enable;
assign mmio_cpu_push  = mmio_cpu_valid && !fifo_full;
```

| Item | Value | Where |
|------|-------|-------|
| Offset | `0x38` (byte), `addr[2] = 1` | `ai_engine_reg_map.v` |
| Read value | `32'd0` | `ai_engine_reg_map.v` |
| Hold depth | 1 word | `axi_ai_engine_top.v` |
| Release condition | `input_sel == 1`, engine enabled, FIFO not full | `axi_ai_engine_top.v` |
| Write while hold full | dropped, no overflow flag | `axi_ai_engine_top.v` |
| Hold cleared by | reset or `pulse_soft_reset` | `axi_ai_engine_top.v` |
| Operand FIFO | 16 deep | `axi_ai_engine_top.v` |
| TB address | `TB_XAI_AI_REG_STREAM_DATA = 0xA000_6038` | `ASIC_Simulation/tb/tb_helpers.sv` |

The TB helper picks the lane from `addr[2]` and then waits:

```systemverilog
// ASIC_Simulation/tb/tb_helpers.sv
task automatic xai_ai_stream_write(input logic [31:0] word);
  ...
    if (TB_XAI_AI_REG_STREAM_DATA[2]) begin
      wdata = {word, 32'h0};
      strb  = 8'hF0;
    end else begin
      wdata = {32'h0, word};
      strb  = 8'h0F;
    end
    axi_lite_master_write(TB_XAI_AI_REG_STREAM_DATA, wdata, strb, resp);
    tb_check_axi_ok("xAI AI STREAM_DATA write", resp);
    repeat (16) @(posedge clk);
```

The order the testcases use is enable, wait for `ucode_loaded`, program `CFG0 = 0x0100_0401` (mode 1, `vector_len` 4, `input_sel` 1), set START, then push the four words.

**Figure 2: One operand from CPU store to FIFO.**
```mermaid
sequenceDiagram
    participant TB as Test or firmware
    participant BR as axi_to_ahb_bridge
    participant RM as ai_engine_reg_map
    participant TOP as axi_ai_engine_top
    participant FIFO as Operand FIFO
    TB->>BR: AXI write 0xA000_6038, wstrb 0xF0
    BR->>RM: AHB write haddr 0x38, upper lane data
    RM->>TOP: mmio_stream_push pulse with wdata
    TOP->>TOP: hold empty so capture word
    TOP->>FIFO: mmio_cpu_push when sel 1, enabled, not full
    TOP->>TOP: hold cleared
    Note over TB: TB waits 16 clocks before next push
```

## Failure / Debug Story
The first `0x38` test wrote with a raw `axi_lite_master_write` and `8'h0F` strobes, the habit from every even-offset register. The engine saw no operands.

The bridge explains why. It rebuilds the AHB word address from the strobes, not from `awaddr[2]`:

```systemverilog
// ASIC_RTL/src/axi_to_ahb_bridge.sv
wire wr_upper = (|wstrb_q[(AXI_DATA_WIDTH/8)-1:AHB_DATA_WIDTH/8]) &&
                !(|wstrb_q[(AHB_DATA_WIDTH/8)-1:0]);
...
ahb_haddr[2] = wr_upper;
```

With `8'h0F`, `wr_upper` is 0, so the AHB address becomes `0x34`, which is `LAYER_STATUS`. The register map has no write case for `0x34`, so the store vanishes with an OKAY response. Nothing errors and nothing reaches the hold register.

Switching to `xai_ai_stream_write` fixed the lane. The second surprise came from the hold register: it is one word deep and drops a write that arrives while it is still full. The old force path never saw this because it waited for `s_axis_tready`. The helper's `repeat (16)` is the TB's answer. It is a settle delay, not a handshake.

**Figure 3: Where the first operand went.**
```mermaid
flowchart TD
    W["Store to 0xA000_6038"] --> S{"wstrb?"}
    S -->|"8'h0F (low lane)"| L["wr_upper = 0<br/>AHB haddr = 0x34"]
    L --> LS["LAYER_STATUS<br/>no write case"]
    LS --> Z["OKAY response<br/>no push reaches the engine"]
    S -->|"8'hF0 (upper lane)"| U["wr_upper = 1<br/>AHB haddr = 0x38"]
    U --> H{"hold empty?"}
    H -->|"yes"| P["capture, then push to FIFO"]
    H -->|"no"| D["write dropped<br/>no overflow flag"]
```

## What Changed

| Surface | Before | After (verified today) |
|---------|--------|------------------------|
| Operand stimulus | `force s_axis_tvalid/tdata` in TB | `xai_ai_stream_write` through the core AXI master |
| Force path | default | only with `+XAI_S_AXIS_OPERAND` (`tb_xai_vision_helpers.svh`) |
| RTL map | `0x00`–`0x34` | `0x38` added in `ai_engine_reg_map.v` |
| TB localparam | none | `TB_XAI_AI_REG_STREAM_DATA` in `tb_helpers.sv` (both trees) |
| QEMU model and header | none | `soc64_cnn_accel.c` and `soc64_regs_cnn_accel.h` use `0x38` |
| `INTEGRATION.md` register table | ends at `HW_CAP 0x20` | still ends at `0x20`; mux table still says sel 1 is `s_axis_*` |
| IP README and INTEGRATION hierarchy | "CSR decode (0x00-0x34)" | unchanged |
| SoC firmware header `test_api_methods_common.h` | `AI_REG_*` up to `0x20` | no `AI_REG_STREAM_DATA` |

**Figure 4: The propagation checklist, with today's gaps.**
```mermaid
flowchart LR
    RTL["RTL reg map<br/>0x38 added"] --> TBH["tb_helpers.sv<br/>localparam + helper"]
    TBH --> TC["tc_xai_nn_simple_cnn<br/>tc_xai_ai_cpu_operand"]
    RTL --> QM["QEMU model<br/>soc64_cnn_accel.c"]
    QM --> QH["soc64_regs_cnn_accel.h"]
    RTL -.-> DOC["INTEGRATION.md table<br/>GAP: stops at 0x20"]
    RTL -.-> FW["test_api_methods_common.h<br/>GAP: no STREAM_DATA"]
    DOC -.-> MERGE{"Merge gate"}
    FW -.-> MERGE
    TC --> MERGE
    QH --> MERGE
```

The QEMU model shares the offset but not the semantics. Each write to `0x38` adds the value into a 64-bit accumulator, and START adds the last sample once more. It is a functional stand-in, not a MAC model.

## Repro / Checklist
From `SoC64/Archive/Simple_RISCV_System/ASIC_RTL`:

```bash
# Golden CNN test through REG_STREAM_DATA
make simulate-directed-only TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN XAI_VISION=1

# Same test through the old force path, for A/B comparison
make simulate-directed-only TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN XAI_VISION=1 SIM_PLUSARGS="+XAI_S_AXIS_OPERAND"

# All 13 xAI directed tests
make xai-directed-regress
```

After the move under `SoC64/Archive/`, the default `XAI_PKG_ROOT` (`../../IP/xAI_VISION_Behavioural`) no longer resolves. Pass `XAI_PKG_ROOT=<repo>/SoC64/IP/xAI_VISION_Behavioural` and `MIPI_CSI2_ROOT` explicitly.

- Compute `addr[2]` for every new register and write it in the doc table next to the offset.
- Write through the lane-aware helper, never a raw `axi_lite_master_write` with a habitual strobe.
- Run with `+VERBOSE_MMIO` and count the `0x38` writes. The count must equal `vector_len`.
- If a register is write-only, read back something adjacent that proves the write landed (`SAMPLES` here).
- Grep for the old range string (`0x00-0x34`) after adding a register. Every hit is a stale doc.
- Give a write-only push register a dropped-write flag, or document that it has none.

## Lessons
1. A new CSR is one RTL edit and five or more propagation edits. Track them as one change.
2. On a 64-to-32 bridge that derives the word from `wstrb`, a wrong strobe moves the write to the neighbouring register. Expect silence, not an error.
3. A one-entry hold register without a drop flag turns timing into data loss. A fixed TB delay hides that; it does not fix it.
4. A force path that waits on `tready` will mask every backpressure property of the real path.
5. Audit the docs against the RTL after the tests pass. Passing tests prove the TB knows the register, not that the integrator does.

## CTA
Pick the last register your team added. List every file that should know its offset: RTL, TB, firmware header, emulator, integration doc. Grep each one. If any is missing, that is your next small PR.
