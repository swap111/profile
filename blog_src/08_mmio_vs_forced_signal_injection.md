# MMIO vs Forced Signal Injection, Why Realistic Paths Matter: My Experiences From The Past: Sweat To Register To Reality

**Category:** SoC Verification · **Level:** Intermediate · **Read time:** 8 min
**Related:** [07 Directed-only mode](07-directed-only-verification-mode.html) · [09 IRQ, done and sticky done](09-irq-done-sticky-done-debug.html) · [27 Adding a stream data register safely](27-adding-stream-data-register-safely.html) · [29 Force hook to real path migration](29-force-hook-to-real-path-migration.html) · [04 Lane-aware MMIO helpers](04-lane-aware-mmio-helpers.html) · Internal: , , 

## Hook
With a hierarchical `force` we could make almost any test pass in five minutes.
The only way to make it pass for the reason firmware cares about was to delete the force and write operands to `REG_STREAM_DATA` at `0xA000_6038`, through the same bridge a CPU store goes through.
Every `force` you remove turns a test that bypasses part of the chip into one that exercises it.

## At a Glance
- **Problem:** AI Engine operands were injected by forcing `s_axis_tvalid` and `s_axis_tdata` inside the xAI top. Earlier peripheral tests forced slave nets the same way.
- **Root cause:** A force skips address decode, the AXI-to-AHB bridge lane select, the CSR write decode and the operand hold buffer. A bug in any of these stays hidden.
- **Fix:** Operands now go in as MMIO writes to `REG_STREAM_DATA` (offset 0x38) through the core AXI master BFM. The `s_axis` force survives only behind `+XAI_S_AXIS_OPERAND`.
- **What the real path taught us:** The register feeds a one-entry hold buffer. A write that arrives while the hold is still full is dropped silently, and no overflow bit is set.
- **Result:** The default xAI directed tests exercise the software-visible path, and the force path is kept only to isolate compute from ingress.

## Context
SoC64 verification moved through three injection styles:

| Stage | Mechanism | What it actually validates |
|-------|-----------|----------------------------|
| Legacy | `force` on slave nets (for example `i_dut.gpio_awvalid`, `i_dut.uart_wdata`) | Peripheral RTL only |
| Directed BFM | Core master quiesced, `axi_lite_master_*` drives `core_*` | Decode, interconnect, bridge, slave |
| Production path | CPU firmware stores or MMIO stream register | Everything software can see |

The AI Engine sits on AHB slot 6 (`0xA000_6000`) inside `xai_vision_ahb_top`, behind the AXI slot 15 bridge. Its operand FIFO has three possible sources, selected by `CFG0[25:24]` (`cfg_input_sel`): 0 = vision, 1 = CPU, 2 = internal feedback. The CPU source accepts either the `s_axis_*` stream port or the MMIO hold word.

**Figure 1: Two ways to reach the CPU operand source.**
```mermaid
flowchart LR
  BFM["TB BFM on core_*"] --> IC["axi_interconnect"]
  IC --> BR["AXI slot 15 to AHB bridge<br/>addr bit 2 selects 32-bit lane"]
  BR --> RM["ai_engine_reg_map<br/>REG_STREAM_DATA 0x38"]
  RM -->|"mmio_stream_push"| HOLD["mmio_hold_valid / mmio_hold_data<br/>one entry"]
  HOLD -->|"mmio_cpu_push"| MUX["Operand source mux<br/>cfg_input_sel"]
  FORCE["+XAI_S_AXIS_OPERAND<br/>force s_axis_tvalid, tdata"] -.->|"debug only"| MUX
  VIS["Vision ai_opmem bus"] --> MUX
  FB["Feedback from memory pool"] --> MUX
  MUX --> FIFO["Operand FIFO (16 deep)"]
  FIFO --> ENG["Dispatch to clusters"]
```

## How It Works

### The default path: an MMIO write through the bridge
`tb_helpers.sv` defines the AI Engine base address and the stream register:

```systemverilog
localparam logic [63:0] TB_XAI_AI_BASE = 64'hA000_6000;
localparam logic [63:0] TB_XAI_AI_REG_STREAM_DATA = TB_XAI_AI_BASE + 64'h38;

task automatic xai_ai_stream_write(input logic [31:0] word);
  ...
  if (TB_XAI_AI_REG_STREAM_DATA[2]) begin
    wdata = {word, 32'h0};  strb = 8'hF0;
  end else begin
    wdata = {32'h0, word};  strb = 8'h0F;
  end
  axi_lite_master_write(TB_XAI_AI_REG_STREAM_DATA, wdata, strb, resp);
  tb_check_axi_ok("xAI AI STREAM_DATA write", resp);
  repeat (16) @(posedge clk);
end
```

Offset 0x38 has address bit 2 clear, so the word travels on the low 32-bit lane with `WSTRB = 0x0F`. The helper respects the lane rule because the bridge selects the 32-bit AHB lane from `addr[2]`.

### The debug path: a force on the stream port
`tb_xai_vision_helpers.svh` keeps the old path, but only when the plusarg asks for it:

```systemverilog
// Operand push: default REG_STREAM_DATA via core AXI master; +XAI_S_AXIS_OPERAND for debug only.
if ($test$plusargs("XAI_S_AXIS_OPERAND")) begin
  // wait for s_axis_tready, then one-cycle force of tvalid/tdata/tlast
end else begin
  xai_ai_push_operand_word(data);   // -> xai_ai_stream_write
end
```

### What the RTL does with the write
In `ai_engine_reg_map.v`, a write to `REG_STREAM_DATA` pulses `mmio_stream_push` for one cycle. In `axi_ai_engine_top.v`, that pulse loads a one-entry hold buffer, but only if the buffer is empty:

```verilog
if (mmio_stream_push && !mmio_hold_valid) begin
    mmio_hold_valid <= 1'b1;
    mmio_hold_data  <= mmio_stream_wdata;
end else if (mmio_cpu_push) begin
    mmio_hold_valid <= 1'b0;
end
assign mmio_cpu_valid = mmio_hold_valid && (cfg_input_sel == 2'd1) && cfg_engine_enable;
assign mmio_cpu_push  = mmio_cpu_valid && !fifo_full;
```

| Signal / register | Location | Behaviour |
|-------------------|----------|-----------|
| `REG_STREAM_DATA` 0x38 | `ai_engine_reg_map.v` | Write-only in effect; a write pulses `mmio_stream_push` |
| `mmio_hold_valid` / `mmio_hold_data` | `axi_ai_engine_top.v` | One-entry hold. Loads only when empty; cleared by soft reset |
| `mmio_cpu_push` | `axi_ai_engine_top.v` | Drains the hold when `input_sel==1`, the engine is enabled and the FIFO is not full |
| `status_operand_overflow` | `axi_ai_engine_top.v` | Set when the selected source is valid but not ready. A write dropped at the hold does not set it |
| `+XAI_S_AXIS_OPERAND` | `tb_xai_vision_helpers.svh` | Debug plusarg; forces `s_axis_tvalid/tdata/tlast` for one cycle after `s_axis_tready` |

**Figure 2: One operand word on the MMIO path.**
```mermaid
sequenceDiagram
  participant TB as xai_ai_stream_write
  participant BR as AXI to AHB bridge
  participant RM as ai_engine_reg_map
  participant H as Hold buffer
  participant F as Operand FIFO
  TB->>BR: AXI write 0xA000_6038 WSTRB 0x0F
  BR->>RM: AHB write offset 0x38
  RM->>H: mmio_stream_push pulse
  alt hold empty
    H->>H: load word, hold_valid=1
  else hold still full
    H->>H: write ignored, no flag
  end
  H->>F: mmio_cpu_push when sel=1, enabled, FIFO not full
  BR-->>TB: B response OKAY
  TB->>TB: repeat 16 clocks before next word
```

## Failure / Debug Story
The force path was quick to write, and that was the trap. A forced `s_axis_tvalid` asks one question: does the compute array produce the right sum when a word appears at its input? It cannot ask whether the CPU can deliver that word. On the real path the word first has to survive decode, the bridge's lane select, the CSR decode at 0x38 and the one-entry hold buffer.

The hold buffer is the subtle part. It has no back-pressure toward the bus. The AHB write completes with OKAY whether or not the word was captured. If a second `STREAM_DATA` write lands while the hold is still occupied, because the FIFO is full, the engine is not enabled or `input_sel` is not 1, the RTL ignores it. It does not overwrite the held word and it does not raise the overflow flag. The symptom is a wrong RESULT with a clean bus log and a clean overflow bit.

That is why `xai_ai_stream_write` waits 16 clocks after every write, why `tc_xai_ai_cpu_operand.svh` sets `CTRL` enable and `CFG0` `input_sel=1` before pushing, and why it compares RESULT against a golden model instead of trusting status bits. That test even prints a `[TB][WARN]` if the overflow bit is set while the golden still matches, so the two signals can never be confused.

Removing slave-side forces also changed the interconnect. When the old GPIO and UART tests forced peripheral ports without a core AW handshake, a slave could raise BVALID while the B mux pointed elsewhere. `axi_interconnect.sv` gained "orphan B completion" to let such a slave finish. A force had produced a bus state that real traffic never would.

**Figure 3: What each injection style can and cannot see.**
```mermaid
flowchart TD
  Q["Operand word must reach the FIFO"] --> S{"Injection style"}
  S -->|"force s_axis_tvalid"| F1["Skips decode, bridge, CSR, hold buffer"]
  F1 --> F2["Compute checked<br/>ingress bugs invisible"]
  S -->|"MMIO REG_STREAM_DATA"| M1["Decode and bridge lane select"]
  M1 --> M2["reg_map 0x38 pulse"]
  M2 --> M3{"Hold buffer empty?"}
  M3 -->|"Yes"| M4["Word captured, drains to FIFO"]
  M3 -->|"No"| M5["Word dropped silently<br/>bus says OKAY, overflow stays 0"]
  M5 --> M6["Golden RESULT check catches it"]
```

## What Changed

| Aspect | Before | After |
|--------|--------|-------|
| Default operand injection | `force` on `s_axis_tvalid` / `s_axis_tdata` | `xai_ai_stream_write` to `0xA000_6038` through `core_*` |
| Force path | Always on | Only with `+XAI_S_AXIS_OPERAND`, labelled debug-only in the helper |
| Peripheral stimulus | Forces on `gpio_*` / `uart_*` slave nets | `axi_lite_master_*` wrappers with system base addresses; README says no slave-side force tasks remain |
| Pacing | One word per cycle | 16 clocks after each `STREAM_DATA` write |
| Pass criterion | Status bits | Golden RESULT compare (`tb_check_u64_fatal`) |
| Remaining debt | Not listed | `docs/ARCHITECTURE.md`: "Gradually replace force-based directed accesses with master-side AXI BFMs" (the BFM itself still uses `force` on the master port) |

**Figure 4: Rules for when a force is still acceptable.**
```mermaid
flowchart TD
  A["New force statement in TB"] --> B{"Which side of the bus?"}
  B -->|"Slave or IP-internal net"| C{"Behind an explicit debug plusarg?"}
  C -->|"No"| D["Reject: migrate to MMIO or BFM"]
  C -->|"Yes"| E["Allow, document as debug-only"]
  B -->|"Master port (core_*)"| F{"Quiesce or BFM driver?"}
  F -->|"Yes"| G["Allow: same path real traffic uses"]
  F -->|"No"| D
  E --> H["Keep a default run without the plusarg in regression"]
```

## Repro / Checklist
Commands from the archived first-integration tree (`SoC64/Archive/Simple_RISCV_System/ASIC_RTL`):

```bash
make simulate-directed-only TESTCASE=TESTCASE_XAI_AI_CPU_OPERAND XAI_VISION=1
make simulate-directed-only TESTCASE=TESTCASE_XAI_AI_CPU_OPERAND XAI_VISION=1 SIM_PLUSARGS="+XAI_S_AXIS_OPERAND"
make xai-directed-regress
```

- Run the same testcase both ways. If the forced run passes and the MMIO run fails, the bug is in ingress (decode, lane, CSR or hold), not in compute.
- Search your tree for `force i_dut` and classify each hit as master-side, debug-plusarg or "migrate".
- The first test for a new IP must use the MMIO/BFM path, never a slave force.
- For any write-only data register, find out what happens to a write that arrives when the register is busy. If the answer is "dropped, no flag", pace the writes and check a golden result.
- Write the debug-only plusargs down in the integration doc next to the register table.

## Lessons
1. A force proves local RTL. An MMIO write proves the product path. You need both, but only the second belongs in the default regression.
2. Keep the force path, but put it behind a plusarg. It is the fastest way to split "compute is wrong" from "ingress is wrong".
3. A data register without back-pressure needs a pacing rule and a visible drop indicator. Ours had the pacing rule (16 clocks) but no indicator, so the golden compare had to do that job.
4. Forcing slave ports can create bus states that real traffic never produces, and then you end up adding RTL (orphan B completion) to survive your own testbench.
5. Forcing on the master side is still a force. Record it as debt until a real master BFM replaces it.

## CTA
Run `rg "force i_dut"` on your verification tree today. Every hit on a slave or IP-internal net is a test that skips part of your memory map. Give each one a plusarg or a migration ticket.
