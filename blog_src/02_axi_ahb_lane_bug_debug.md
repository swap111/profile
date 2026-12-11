# AXI-to-AHB Bridge Debug: The `addr[2]` Lane Bug That Broke CSR Writes: My Experiences From The Past: Sweat To Register To Reality

**Category:** SoC Integration / Bus Debug · **Level:** Advanced · **Read time:** 9 min
**Related:** [01 Directed-test bring-up](01-soc-bringup-directed-tests.html) · [04 Lane-aware MMIO helpers](04-lane-aware-mmio-helpers.html) · [15 Robust result readback](15-robust-result-readback-mixed-width.html) · 105 AI CSR readback P1 · 89 AXI64-to-AHB32 CSR bridge

## Hook
The directed test of the AI engine CSRs passed. The CPU test wrote `CTRL = ENABLE | IRQ_EN` (`0x3`), then `CFG0` and `TARGET`, and read back `0x0000_0000`.
Same registers, same addresses, two different truths. The 64-to-32-bit bridge in between was not honouring the byte strobes, and the AI slave had a strobe bug of its own.

## At a Glance
- **Problem:** CPU-initiated writes to 32-bit AHB CSRs behind the AXI-to-AHB bridge read back as zero. A directed test of the same registers passed.
- **Root cause (two bugs stacked):** (1) `axi_to_ahb_bridge.sv` ignored `wstrb` entirely. It always sent the low 32-bit lane to the captured address and always returned read data in the low lane. (2) The AI CSR slave `ahb_lite_ai_ctrl.v` derived its write strobe combinationally from `HSIZE`, so the strobe collapsed to byte-only once the bus went idle. Only byte 0 of each CSR was ever written.
- **Fix:** capture `wstrb` and derive `wr_upper`, which drives `HADDR[2]` and selects the `HWDATA` lane. Mux read data into the AXI lane chosen by `addr_q[2]`, without touching `HADDR` on reads. Register the slave's write strobe in the address phase.
- **Result:** lane-aware accessors on both sides (`mmio32_write` in firmware, `xai_ai_csr_write` in the TB). The same bridge lane logic now lives in the CVA6-based tree's `soc/rtl/soc64/axi_to_ahb_bridge.sv`.

## Context
SoC64 connects a 64-bit AXI world (the RISC-V load/store unit) to 32-bit AHB slaves: UART, GPIO, the LPDDR5 and DMA CSRs, and the xAI Vision and AI engine blocks. In the original Simple RISC-V tree (now archived) the bridge is `ASIC_RTL/src/axi_to_ahb_bridge.sv`, sitting on AXI slot 15. The AI engine CSR block is AHB slot 6 at `0xA000_6000`, behind `ahb_interconnect_16`.

The core's store path is the tricky part. As the bridge source puts it: "The RISC-V core may emit bus-width-aligned awaddr for narrow stores (e.g. awaddr=0x...000 with wstrb=0xF0 for a 32-bit write at +4)." The address alone does not say which 32-bit word you meant. The strobes do.

At the time, the directed xAI CSR test drove the AI engine's AHB port with a direct AHB BFM. The integration notes record this: "same CSR register checks pass in the directed testcase (which uses a direct AHB BFM) but fail in the CPU testcase". So the directed test never crossed the bridge, which is why the two disagreed.

**Figure 1: Where the value travels: CPU store vs the old directed path.**

```mermaid
flowchart LR
  CPU["simple_riscv_core<br/>64-bit AXI LSU"] --> XBAR["axi_interconnect"]
  XBAR --> BR["axi_to_ahb_bridge<br/>AXI slot 15<br/>64-bit to 32-bit"]
  BR --> AHB["ahb_interconnect_16"]
  AHB --> AI["Slot 6: ahb_lite_ai_ctrl<br/>AI engine CSR<br/>0xA000_6000"]
  AHB --> UG["Slots 1-2: ahb_uart, ahb_gpio"]
  BFM["Directed AHB BFM<br/>(old xAI CSR test)"] -. "bypassed the bridge" .-> AI
```

## How It Works
The AI engine registers involved (TB `tb_helpers.sv` and firmware `test_api_methods_common.h` agree):

| Register | Offset | Address | `addr[2]` | 32-bit lane on 64-bit AXI |
|----------|--------|---------|-----------|---------------------------|
| CTRL | `+0x00` | `0xA000_6000` | 0 | low `[31:0]` |
| CFG0 | `+0x04` | `0xA000_6004` | 1 | high `[63:32]` |
| TARGET | `+0x08` | `0xA000_6008` | 0 | low |
| STATUS | `+0x10` | `0xA000_6010` | 0 | low |
| RESULT_LO | `+0x14` | `0xA000_6014` | 1 | high |
| RESULT_HI | `+0x18` | `0xA000_6018` | 0 | low |
| STREAM_DATA | `+0x38` | `0xA000_6038` | 0 | low |

The fixed bridge treats writes and reads differently, on purpose.

```systemverilog
// Write: upper AHB word only when only high strobes are set (SW/SH/SB at +4..+7)
wire wr_upper = (|wstrb_q[(AXI_DATA_WIDTH/8)-1:AHB_DATA_WIDTH/8]) &&
                !(|wstrb_q[(AHB_DATA_WIDTH/8)-1:0]);
// Read: lane select from the captured address
wire rd_upper = addr_q[2];

S_WR_ADDR: ahb_haddr = addr_q[AHB_ADDR_WIDTH-1:0];
           ahb_haddr[2] = wr_upper;   // reconstruct word select from strobes
S_WR_DATA: ahb_hwdata = wr_upper ? wdata_q[63:32] : wdata_q[31:0];
S_RD_ADDR: ahb_haddr = addr_q[AHB_ADDR_WIDTH-1:0];   // exact, never rewritten
S_RD_RESP: if (rd_upper) axi_rdata[63:32] = hrdata_q;
           else          axi_rdata[31:0]  = hrdata_q;
```

Two rules are written into the source as comments:
- **Reads keep the exact address.** "Do NOT change ahb_haddr[2] on reads — byte offsets (e.g. CSR +0x18) must stay exact; only S_RD_RESP lane mux uses addr_q[2]." (added the day after the main fix, together with registering `HRDATA`/`HRESP` at the handshake).
- **A full 64-bit store is a low-lane write.** "Full-width SD (wstrb=0xFF) maps to a single AHB word using the *low* 32-bit lane. Firmware must put AHB peripheral payloads in bits[31:0] (prefer mmio32_write) or split 64-bit stores into two SW operations."

The testbench writer mirrors the contract in `xai_ai_csr_write`:

```systemverilog
// axi_to_ahb_bridge: addr[2] selects 32-bit lane on 64-bit AXI
if (reg_addr[2]) begin
  wdata = {csr_val, 32'h0};
  strb  = 8'hF0;
end else begin
  wdata = {32'h0, csr_val};
  strb  = 8'h0F;
end
```

**Figure 2: Write lane reconstruction vs read lane mux.**

```mermaid
flowchart TB
  subgraph WR["Write path"]
    W1["AXI AW + W<br/>awaddr, wdata 64b, wstrb 8b"] --> W2{"wstrb 7:4 set AND<br/>wstrb 3:0 clear?"}
    W2 -- "yes" --> W3["wr_upper = 1<br/>HADDR bit 2 = 1<br/>HWDATA = wdata 63:32"]
    W2 -- "no (incl. 0xFF)" --> W4["wr_upper = 0<br/>HADDR bit 2 = 0<br/>HWDATA = wdata 31:0"]
  end
  subgraph RD["Read path"]
    R1["AXI AR<br/>araddr exact"] --> R2["HADDR = addr_q unchanged"]
    R2 --> R3["HRDATA sampled at HREADY<br/>into hrdata_q"]
    R3 --> R4{"addr_q bit 2?"}
    R4 -- "1" --> R5["rdata 63:32 = hrdata_q"]
    R4 -- "0" --> R6["rdata 31:0 = hrdata_q"]
  end
```

## Failure / Debug Story
**Symptom.** `test_xai_ai_engine_csr.c` writes CTRL, CFG0 and TARGET with `mmio32_write`, then reads each one back. The reads came back `0x00000000` (recorded as known issue "P1" in `IP/xAI_VISION_Behavioural/docs/INTEGRATION.md`). Other CPU tests on AHB slots, such as `ahb_uart_gpio_slots`, passed. The directed CSR test passed too.

**What the waveform and the RTL showed** (fix commit, 26 May 2026):
- The old bridge never captured `wstrb`. It literally had `assign _unused = axi_wstrb[0];`. `HWDATA` was always `wdata[31:0]`, `HADDR` was always the captured AXI address, and read data always went to `rdata[31:0]`.
- So a 32-bit store to CFG0 (`+0x4`), which the core can emit as an aligned address with `wstrb = 0xF0`, arrives at AHB as a write to the `+0x0` word carrying the *low-lane* bytes. That is consistent with both symptoms: CFG0 never written, CTRL overwritten.
- Separately, `ahb_lite_ai_ctrl.v` computed `reg_wr_strb` combinationally from `HSIZE`. By the time the registered write was applied, the bus had gone idle and the strobe had collapsed to `4'b0001`. Only byte 0 of each CSR could change.
- The old bridge also held `HSEL`/`NONSEQ` asserted in the response states. The fix removed these "phantom NONSEQ" cycles.

**Why the directed test lied by omission.** It drove the slave's AHB port directly, so neither the strobe handling nor the lane mux was in its path. It was a correct test of the wrong scope.

The TB still carries one defensive scar. `tb_xai_assemble_result64` drops a low word equal to `0x0000_040a` when the high word is non-zero, with the comment "When addr[2] lane mux returns STATUS junk on LO, prefer the HI-beat word." Treat that as a smell to review, not as a pattern to copy.

**Figure 3: Where the CFG0 value got lost (before the fix).**

```mermaid
sequenceDiagram
  participant FW as Firmware mmio32_write
  participant C as Core AXI LSU
  participant B as Bridge (old)
  participant S as ahb_lite_ai_ctrl
  FW->>C: store 32-bit to 0xA000_6004 (CFG0)
  C->>B: awaddr aligned to 0xA000_6000 with wstrb 0xF0 and value in wdata 63:32
  Note over B: wstrb ignored, HADDR bit 2 stays 0
  B->>S: AHB write HADDR 0xA000_6000 with HWDATA from wdata 31:0
  Note over S: CTRL word written with wrong lane, strobe collapses to byte 0
  FW->>C: load 32-bit from 0xA000_6004
  C->>B: AR 0xA000_6004
  B->>S: AHB read 0xA000_6004
  S-->>B: CFG0 never written, returns 0
  B-->>C: rdata 31:0 holds the word, 63:32 is zero
  C-->>FW: readback 0x0000_0000
```

## What Changed

| Item | Before | After |
|------|--------|-------|
| `wstrb` in bridge | Ignored (`_unused = axi_wstrb[0]`) | Captured into `wstrb_q` with the W beat |
| Write word select | `HADDR` = AXI address as-is | `HADDR[2] = wr_upper`, `[1:0]` kept 0 for word `HSIZE` |
| Write data lane | Always `wdata[31:0]` | `wr_upper ? wdata[63:32] : wdata[31:0]` |
| Read address | (not a rule) | Exact `addr_q`, `HADDR[2]` never rewritten on reads |
| Read data lane | Always `rdata[31:0]` | `rd_upper = addr_q[2]` selects the lane, data from registered `hrdata_q` |
| AI slave write strobe | Combinational from `HSIZE`, collapsed on idle | Registered with the write-phase signals |
| Firmware accessor | Mixed 64-bit stores possible | `mmio32_write` / `mmio32_read` (comment explains the +4/+8 hazard) |
| TB accessor | Direct AHB BFM for xAI CSRs | `xai_ai_csr_write/read` through the core AXI port with lane-aware `wstrb` |

**Figure 4: Mixed-width bridge audit, as a checklist.**

```mermaid
flowchart TD
  A["Pick one CSR at addr bit 2 = 1<br/>(e.g. +0x4) and one at bit 2 = 0 (e.g. +0x18)"] --> B["Write each from the TB through the real master port"]
  B --> C["Write each from firmware with a 32-bit store"]
  C --> D{"Waveform: HADDR bit 2 matches<br/>the strobed half?"}
  D -- "no" --> E["Fix write lane reconstruction"]
  D -- "yes" --> F{"HWDATA carries the strobed lane?"}
  F -- "no" --> E
  F -- "yes" --> G{"Read HADDR equals the exact AXI address?"}
  G -- "no" --> H["Remove read-side address rewrite"]
  G -- "yes" --> I{"rdata lane matches araddr bit 2?"}
  I -- "no" --> J["Fix read lane mux"]
  I -- "yes" --> K{"Slave write strobe registered<br/>in address phase?"}
  K -- "no" --> L["Register strobe with write-phase signals"]
  K -- "yes" --> M["TB and CPU agree: done"]
```

## Repro / Checklist
From `SoC64/Archive/Simple_RISCV_System`:

```bash
# Directed AI CSR test (now through the core AXI port)
make -C ASIC_RTL simulate-directed-only XAI_VISION=1 \
  TESTCASE=TESTCASE_XAI_AI_ENGINE_CSR

# CPU side of the same registers (stage first, then run)
make -C ./software/testcases/simple_core_cpu_tests TEST=xai_ai_engine_csr stage
# (cpu-regress uses TESTCASE_ALL for xai tests; the GPIO 0xA5/0x5A marker decides)
make -C ./ASIC_RTL simulate-cpu-only XAI_VISION=1 TESTCASE=TESTCASE_ALL

# Whole xAI CPU set (13 tests)
make -C ASIC_RTL xai-cpu-regress
```

- [ ] For any CSR at `+0x4`, `+0xC`, `+0x14`: check `awaddr`, `wstrb` and `HADDR[2]` together on the waveform.
- [ ] Compare one TB write and one CPU `sw` to the same address. They must produce the same AHB transfer.
- [ ] Read `RESULT_HI` (`+0x18`) after a known write. If the low lane shows STATUS-like data, suspect the read path.
- [ ] Confirm the slave latches its write strobe in the address phase, not from live `HSIZE`.
- [ ] Never do a 64-bit store to a 32-bit AHB peripheral unless the payload is in bits `[31:0]`.

## Lessons
1. **Mixed-width bridges are not memcpy.** AXI speaks in aligned addresses plus strobes. AHB speaks in `HADDR[2]` plus `HSIZE`. The bridge must translate between them, and the translation differs for writes and reads.
2. **Writes reconstruct, reads preserve.** Derive the write word from `wstrb`. Never rewrite the read address. Choose the read lane from `addr[2]`.
3. **One bus bug often hides another.** The bridge fix alone would not have made CTRL read back correctly. The slave's collapsing strobe was waiting behind it.
4. **A directed test that bypasses the bridge cannot find bridge bugs.** Scope matters more than pass rate.
5. **Encode the rule where the next person will look.** The two lane rules are comments in the bridge, and the TB writer has the same rule in its own comment.
6. **Workarounds in the TB are debt.** A junk-value filter in a result helper should come with an owner and an exit plan.

## CTA
Audit every 64-to-32 bridge in your SoC with one CSR write and read at `addr[2] = 1` (`+0x4`, `+0x14`) and one at `addr[2] = 0` (`+0x18`). Do it from the testbench through the real master port, and then from firmware. If they disagree, the bridge is your first suspect, and the slave's strobe logic is your second.
