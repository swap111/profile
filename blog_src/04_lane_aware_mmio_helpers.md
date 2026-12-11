# Lane-Aware MMIO Helpers: Surviving 64-Bit Buses and 32-Bit CSRs: My Experiences From The Past: Sweat To Register To Reality

**Category:** SoC Verification · **Level:** Intermediate · **Read time:** 8 min
**Related:** [02 AXI/AHB lane bug debug](02-axi-ahb-lane-bug-debug.html) · [15 Robust result readback](15-robust-result-readback-mixed-width.html) · [19 Verification helper task design](19-verification-helper-task-design.html) · 89 AXI64 to AHB32 CSR bridge

## Hook
`axi_lite_master_write(addr, {32'h0, data}, 8'h0F, resp)` is the line everybody copy-pastes for a 32-bit CSR.
It works at `+0x00`, `+0x08`, `+0x10`. At `+0x04` it does not fail. It quietly writes a different register.
The bridge picks the AHB word from the write strobes, not from the address.

## At a Glance
- **Problem:** a 64-bit AXI master talks to 32-bit AHB CSRs. Every testcase author was handling the lane split by hand, slightly differently.
- **Root cause:** the AXI-to-AHB bridge uses `wstrb` to choose the AHB word on writes and `addr[2]` to place read data on reads. A wrong strobe at an odd word offset redirects the write to the even word below it.
- **Fix:** one helper layer (`xai_ai_csr_write/read`, `xai_ai_stream_write`, `tb_axi_rdata_word32`, `tb_xai_assemble_result64`) that encodes the lane rule once.
- **Result:** xAI testcases such as `tc_xai_nn_simple_cnn` talk in registers, not strobes. Raw bus calls that remain are now visible exceptions.

## Context
This is the SoC64 bring-up SoC with the simple RV64I core (now archived in `SoC64/Archive/Simple_RISCV_System`). The testbench drives the core's AXI master port (`core_aw*`, `core_w*`) with 64-bit data and an 8-bit `wstrb`. AXI slot 15 opens a window of 16 AHB slots, 4 KiB each. The xAI AI engine sits in AHB slot 6 at `0xA000_6000` with 32-bit CSRs.

Two address bits matter:

- `addr[2]` selects the lower or upper 32-bit lane of the 8-byte AXI word.
- `wstrb[3:0]` vs `wstrb[7:4]` says which half carries valid write bytes.

**Figure 1: Where the lane split happens (SoC64 simple-core SoC slice).**

```mermaid
flowchart LR
    TB["tb_asic_top<br/>axi_lite_master_write/read"] --> CORE["core AXI master port<br/>64-bit data, 8-bit wstrb"]
    CPU["simple_riscv_core<br/>(firmware mmio32_write)"] --> CORE
    CORE --> XBAR["axi_interconnect"]
    XBAR -->|"slot 15"| BR["axi_to_ahb_bridge<br/>64-bit AXI to 32-bit AHB"]
    BR --> AHB["ahb_interconnect_16<br/>16 x 4 KiB slots"]
    AHB -->|"slot 1"| UART["ahb_uart"]
    AHB -->|"slot 2"| GPIO["ahb_gpio"]
    AHB -->|"slot 3"| LP["ahb_lpddr5_csr<br/>0xA000_3000"]
    AHB -->|"slot 6"| AI["xAI AI engine CSR<br/>0xA000_6000"]
```

## How It Works

### The bridge rule (`ASIC_RTL/src/axi_to_ahb_bridge.sv`)
```systemverilog
// Upper AHB word when only high strobes are set (SW/SH/SB at +4..+7).
wire wr_upper = (|wstrb_q[(AXI_DATA_WIDTH/8)-1:AHB_DATA_WIDTH/8]) &&
                !(|wstrb_q[(AHB_DATA_WIDTH/8)-1:0]);
// Read lane: place 32-bit hrdata in upper/lower half of 64-bit axi_rdata.
wire rd_upper = addr_q[2];
...
ahb_haddr[2] = wr_upper;   // in S_WR_ADDR
```
The bridge comment also records that a full-width store (`wstrb=0xFF`) maps to a single AHB word using the low lane. Writes are steered by strobes. Reads are steered by address. That asymmetry is exactly what a hand-written testcase gets wrong.

### AI engine CSR map (TB localparams, mirrored from `ai_engine_reg_map.v` and `docs/INTEGRATION.md`)

| Register | Offset | `addr[2]` | Lane | Notes |
|---|---|---|---|---|
| CTRL | 0x00 | 0 | low | enable, irq_en, start, soft_reset, clr bits 8/9 |
| CFG0 | 0x04 | 1 | high | mode [7:0], vector_len [23:8], input_sel [25:24] |
| TARGET | 0x08 | 0 | low | target_tops_x10 |
| STATUS | 0x10 | 0 | low | busy, done, overflow, ucode_loaded (bits 0..3) |
| RESULT_LO | 0x14 | 1 | high | accumulator low |
| RESULT_HI | 0x18 | 0 | low | accumulator high |
| SAMPLES | 0x1C | 1 | high | samples consumed |
| STREAM_DATA | 0x38 | 0 | low | CPU operand push |

### The helper layer (`ASIC_Simulation/tb/tb_helpers.sv`)
```systemverilog
// 32-bit CSR value from a 64-bit AXI read (lane selected by byte address bit[2]).
function automatic logic [31:0] tb_axi_rdata_word32(
  input logic [63:0] addr, input logic [63:0] rdata);
  if (addr[2]) tb_axi_rdata_word32 = rdata[63:32];
  else          tb_axi_rdata_word32 = rdata[31:0];
endfunction

// AHB-window CSR read: bridge may return the 32-bit word in either lane; OR both.
function automatic logic [31:0] tb_axi_rdata_csr32(input logic [63:0] rdata);
  tb_axi_rdata_csr32 = rdata[31:0] | rdata[63:32];
endfunction

task automatic xai_ai_csr_write(input logic [63:0] reg_addr, input logic [31:0] csr_val);
  ...
  if (reg_addr[2]) begin wdata = {csr_val, 32'h0}; strb = 8'hF0; end
  else             begin wdata = {32'h0, csr_val}; strb = 8'h0F; end
  axi_lite_master_write(reg_addr, wdata, strb, resp);
  tb_check_axi_ok("xAI AI CSR write", resp);
endtask
```
`xai_ai_csr_read` reads 64 bits, checks the response and returns `tb_axi_rdata_word32(reg_addr, rd_data)`. `xai_ai_stream_write` applies the same rule to `TB_XAI_AI_REG_STREAM_DATA` and waits 16 clocks after each push. `tb_axi_rdata_csr32` is the "either lane" fallback; `lpddr5_behav_init` uses it to poll `STATUS.init_done`.

**Figure 2: Write lane reconstruction vs read lane mux.**

```mermaid
sequenceDiagram
    participant TB as Testcase
    participant H as xai_ai_csr_write/read
    participant BR as axi_to_ahb_bridge
    participant CSR as AI engine CSR
    TB->>H: write CFG0 (0xA000_6004) value V
    H->>H: addr[2]=1 so wdata={V,0} and wstrb=0xF0
    H->>BR: AW+W 64-bit beat
    BR->>BR: wr_upper=1 so haddr[2]=1 and hwdata=wdata[63:32]
    BR->>CSR: AHB write word 0x04
    TB->>H: read STATUS (0xA000_6010)
    H->>BR: AR 64-bit
    BR->>CSR: AHB read word 0x10
    CSR-->>BR: hrdata 32-bit
    BR-->>H: rd_upper=0 so rdata[31:0]=hrdata
    H-->>TB: tb_axi_rdata_word32 returns rdata[31:0]
```

### The 64-bit result
`tb_xai_assemble_result64` builds `{hi_w, lo_w}` from two lane-selected reads. It also carries a defensive rule: if the LO word reads `0x0000_040a` and HI is non-zero, prefer `{32'h0, hi_w}`. The code comment says this covers the `addr[2]` lane mux returning STATUS junk on LO. It is a workaround with a known signature, written down in one place, not a fix scattered across tests.

## Failure / Debug Story
The integration notes for the xAI IP (`IP/xAI_VISION_Behavioural/docs/INTEGRATION.md`, "P1 — xAI CPU testcase CSR readback failure") record the symptom we kept hitting. CSR checks passed in the IP-level testcase, which uses a direct AHB BFM. The same checks through the full path (64-bit AXI → interconnect → AXI-to-AHB bridge → AHB slave) read back `0x00000000` for registers that were just written, such as CTRL and CFG0. The suspected cause was lane placement in the 64→32 conversion.

The bridge RTL explains why CFG0 is the classic victim. CFG0 is at `+0x04`. A copy-pasted `{32'h0, data}` with `wstrb=0x0F` sets no upper strobes, so `wr_upper=0` and the bridge drives `haddr[2]=0`. The write lands on CTRL at `+0x00`. The response is OKAY. No error. Readback of CFG0 then shows its reset value, and CTRL now holds whatever CFG0 was meant to be.

The read side fails the other way. The bridge places `hrdata` by `addr[2]` and leaves the other lane zero. A test that reads `+0x14` and looks at `rd_data[31:0]` sees zero, while the real value sits in `[63:32]`.

Not every raw access is wrong. `tc_xai_vision_ai_e2e.svh` still polls `rd_data[3]` and `rd_data[1]` on raw reads of STATUS at `+0x10`. That works because `+0x10` is a low-lane offset. It works by luck of the offset, not by design, and it is the next thing to move to the helper.

**Figure 3: Where the CFG0 value got lost.**

```mermaid
flowchart TD
    A["Testcase writes CFG0 at 0xA000_6004<br/>wdata = {32'h0, V}, wstrb = 0x0F"] --> B{"Any upper strobe set?<br/>wstrb[7:4] != 0"}
    B -->|"No"| C["wr_upper = 0<br/>bridge drives haddr[2] = 0"]
    C --> D["AHB write lands at +0x00 (CTRL)<br/>BRESP = OKAY"]
    D --> E["CFG0 readback = reset value<br/>CTRL corrupted"]
    B -->|"Yes, wstrb = 0xF0"| F["wr_upper = 1<br/>hwdata = wdata[63:32]"]
    F --> G["AHB write lands at +0x04 (CFG0)"]
    G --> H["Readback via tb_axi_rdata_word32<br/>takes rdata[63:32]"]
```

## What Changed

| Area | Before | After |
|---|---|---|
| AI CSR writes | Raw `axi_lite_master_write` with hand-built data and strobe | `xai_ai_csr_write(reg, val)` derives lane from `reg[2]` and checks `resp` |
| AI CSR reads | `rd_data[31:0]` everywhere | `xai_ai_csr_read` returns the lane chosen by `addr[2]` |
| Operand push | Force on `s_axis` | `xai_ai_stream_write` to `STREAM_DATA (+0x38)` through the real bus |
| 64-bit result | Two reads, ad hoc concatenation | `xai_ai_read_result64` → `tb_xai_assemble_result64` |
| Offsets | Literals in each test | `TB_XAI_AI_REG_*` localparams; firmware `AI_REG_*` in `test_api_methods_common.h` |
| Firmware | 64-bit stores possible | `mmio32_write/read` (32-bit `sw`/`lw`), comment warns about `+4/+8` |

**Figure 4: The helper layer as the only door to the bus.**

```mermaid
flowchart LR
    subgraph TESTS["Testcases"]
        T1["tc_xai_nn_simple_cnn"]
        T2["tc_xai_ai_engine_csr"]
        T3["tc_xai_ai_soft_reset"]
    end
    subgraph HELPERS["tb_helpers.sv"]
        W["xai_ai_csr_write"]
        R["xai_ai_csr_read"]
        S["xai_ai_stream_write"]
        A["tb_xai_assemble_result64"]
        L["tb_axi_rdata_word32"]
    end
    T1 --> W
    T1 --> S
    T1 --> A
    T2 --> W
    T2 --> R
    T3 --> W
    R --> L
    A --> L
    W --> BUS["axi_lite_master_write/read<br/>core AXI master port"]
    R --> BUS
    S --> BUS
```

## Repro / Checklist
From `SoC64/Archive/Simple_RISCV_System/ASIC_RTL`, in an MSYS2 MINGW64 shell on Windows:
```bash
make simulate-directed-only TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN XAI_VISION=1 SIM_PLUSARGS="+NO_VCD +VERBOSE_MMIO"
# all xAI directed tests:
make xai-directed-regress
```
`XAI_VISION=1` adds `+define+ENABLE_XAI_VISION` and the xAI file lists; without it the xAI testcases stop with a `$fatal` that says so. `+VERBOSE_MMIO` prints every `[TB][MMIO] WRITE ... strb=0x..` line, so the strobe for each register is visible in the log.

Checklist:
- [ ] For every 32-bit CSR, write down `addr[2]` next to the offset in the register table.
- [ ] Writes at `+0x4`/`+0xC`: strobe must be `0xF0`, data in `[63:32]`.
- [ ] Reads: take the lane from `addr[2]`, never assume `[31:0]`.
- [ ] Never use `wstrb=0xFF` for an AHB CSR; the bridge maps it to the low word.
- [ ] Ban raw `axi_lite_master_*` in AI testcase bodies; grep for it in review.
- [ ] When you add a register at an odd word offset, add a write-then-read probe of it and of its even neighbour.
- [ ] Keep `TB_XAI_AI_REG_*`, firmware `AI_REG_*` and `INTEGRATION.md` in step.

## Lessons
1. A bridge that steers writes by strobe and reads by address is legal and common. Your testbench must model both rules, not one.
2. The dangerous offsets are the odd 32-bit words (`+0x04`, `+0x0C`, `+0x14`, `+0x1C`). A wrong strobe there does not error; it overwrites the neighbour.
3. Always probe a neighbour register after a write. "CFG0 reads back reset value" is the symptom. "CTRL changed" is the proof.
4. Helper functions are an API between verification and software. Encode bus physics once, then let test authors think in registers.
5. A workaround with a known signature (`0x0000_040a`) belongs in one helper with a comment, not in every test.
6. Passing raw accesses at even offsets are latent bugs. Move them before someone copies them to an odd offset.

## CTA
Grep your testbench for hand-built `{32'h0, ...}` writes. For each one, check `addr[2]`. If any sit at an odd word offset, you have found your next "the IP is broken" ticket before it is filed.
