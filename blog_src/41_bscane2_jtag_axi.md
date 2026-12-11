# BSCANE2 USER1 72-Bit JTAG-to-AXI Fabric Scan: My Experiences From The Past: Sweat To Register To Reality

**Category:** FPGA Emulation · **Level:** Advanced · **Read time:** 8 min
**Related:** [40 Genesys 2 command map](40-genesys2-command-map.html) · 42 OpenOCD halt/resume · 43 ROM vs RAM boot · 65 RAM firmware JTAG load · 91 PULP riscv-dbg dm_top · 97 JTAG stub vs BSCAN debug

## Hook
We had one USB cable per Genesys 2 board and no spare external JTAG probes.
So the FPGA's own configuration JTAG chain became the debug transport: a Xilinx `BSCANE2` primitive on USER1, a 72-bit shift register, and a tiny AXI master inside the SoC.
The hard part was not the scan chain. It was moving one command safely from the TCK domain into a 50 MHz SoC clock and moving the answer back.

## At a Glance
- **Problem:** Load DRAM images, peek and poke registers, and halt or resume the RISC-V core on the SoC64 Simple SoC FPGA build, with only the board's PROG/JTAG USB port.
- **Mechanism:** `bscan_axi_dbg.sv` instantiates `BSCANE2 #(.JTAG_CHAIN(1))`. A 72-bit DR carries `{RnW, cmd, addr, data}`. On UPDATE it toggles a request flag that a 2-flop synchroniser turns into one pulse in `clk_i`. A 6-state FSM then issues a single 32-bit AXI beat with ID `12'h802`.
- **Return path:** `busy` and `rdata` are double-flopped back into the TCK domain and loaded on the next CAPTURE, so a read always takes two DR shifts.
- **Where it sits:** third master on `axi_mux_3m1s`, lowest priority (CPU > DMA > BSCAN).
- **Result:** memory load and readback through the same cable Vivado uses. Halt and resume reach the core's `debug_req_i` port, but this core does not act on it (see article 42). The full RISC-V Debug Module path is a separate flow and was never in this netlist.

## Context
The Simple RISC-V SoC (now under `SoC64/Archive/Simple_RISCV_System/`) ran on a Digilent Genesys 2 (`xc7k325tffg900-2`). `fpga_top.v` divides the 200 MHz board clock by 4 and instantiates `asic_top` plus `bscan_axi_dbg`. The bridge's `debug_req_o` drives the core's debug request input, and its AXI master port lands on master 2 of the 3-to-1 mux in `asic_top`.

**Figure 1: Where the BSCAN bridge lives in the FPGA build.**
```mermaid
flowchart LR
  PC["Host PC<br/>OpenOCD genesys2_bscan.cfg"] -->|"USB, FTDI 0x0403:0x6010"| TAP["XC7K325T config TAP<br/>irlen 6, USER1 IR 0x02"]
  TAP --> BS["BSCANE2 JTAG_CHAIN=1"]
  subgraph FT["fpga_top.v"]
    BS --> BR["bscan_axi_dbg<br/>72-bit DR + AXI FSM"]
    subgraph AT["asic_top"]
      CPU["simple_riscv_core<br/>master 0, highest"]
      DMA["DMA<br/>master 1"]
      MUX["axi_mux_3m1s"]
      XB["AXI interconnect<br/>16 slots"]
    end
    BR -->|"master 2, lowest<br/>AXI ID 0x802"| MUX
    BR -->|"debug_req_o"| CPU
    CPU --> MUX
    DMA --> MUX
    MUX --> XB
  end
  XB --> MEM["0x8000_0000 memory<br/>UART, GPIO, slot 15 bridge"]
```

## How It Works
The protocol header in `FPGA_RTL/src/bscan_axi_dbg.sv`:

```systemverilog
// 72-bit shift register protocol (MSB shifted first):
//   [71]      RnW     1 = read, 0 = write
//   [70:68]   cmd     000 = memory access
//                     001 = halt core  (assert debug_req)
//                     010 = resume     (deassert debug_req)
//                     011 = status query (returns {busy, halted, ...})
//   [67:64]   reserved
//   [63:32]   address (32-bit)
//   [31:0]    wdata   (write) / rdata (read, loaded on CAPTURE)
```

| Field / signal | Value in RTL | Why it matters |
|---|---|---|
| `BSCANE2 JTAG_CHAIN` | `1` (USER1) | OpenOCD selects it with IR `0x02` |
| Shift register width | `SR_WIDTH = 72` | Must match `SR_BITS 72` in the OpenOCD cfg |
| AXI ID | `DBG_AXI_ID = 12'h802` | Lets you spot debug traffic in a waveform or ILA |
| AXI beat | `awlen=0`, `awsize=3'b010`, `wstrb=8'h0F` | One 32-bit write into the low half of the 64-bit bus |
| Address | `{32'b0, addr_q}` | Only 32-bit addresses reach the SoC |
| CAPTURE load | `{busy, 7'b0, 32'b0, rdata}` | Read data and busy bit come back on the next shift |
| Status reply | `{30'b0, halt_q, busy_q}` | `bscan_status` reads halted and busy |
| Simulation | BSCANE2 stubbed outside `SYNTHESIS` | XSIM and Verilator need no `glbl` or unisim BSCANE2 |

The crossing, as it is in the RTL:

```systemverilog
// TCK domain: latch command on UPDATE and toggle request
if (bscan_update && bscan_sel) begin
  cmd_latch_q   <= sr_q;
  cmd_req_tck_q <= ~cmd_req_tck_q;
end
// clk_i domain: 2-flop sync, edge detect
req_meta1 <= cmd_req_tck_q;
req_sync  <= req_meta1;
req_prev  <= req_sync;
assign cmd_pending = (req_sync ^ req_prev);
```

The 72-bit `cmd_latch_q` itself is not synchronised. It is sampled only when `cmd_pending` fires, two or three `clk_i` cycles after the toggle, by which time it has been stable since UPDATE. That is the whole CDC argument, and the RTL comment states it.

**Figure 2: One write and one read, end to end.**
```mermaid
sequenceDiagram
  participant O as OpenOCD
  participant T as TCK domain sr_q
  participant S as clk_i domain FSM
  participant X as AXI fabric
  O->>T: irscan 0x02, drscan 72 bits, write cmd
  T->>T: UPDATE latches cmd, toggles req
  T-->>S: req via 2-flop sync
  S->>X: AW then W, ID 0x802
  X-->>S: B response
  S->>S: busy_q low, back to IDLE
  O->>T: drscan 72 bits, read cmd with RnW=1
  T-->>S: toggle req
  S->>X: AR
  X-->>S: R data, low 32 bits kept
  S-->>T: rdata and busy via 2-flop sync on TCK
  O->>T: second drscan of zeros
  T-->>O: CAPTURE returns busy and rdata
```

**Figure 3: The sys-clock FSM in bscan_axi_dbg.**
```mermaid
stateDiagram-v2
  state "DBG_IDLE" as IDLE
  state "DBG_WR_ADDR" as WRA
  state "DBG_WR_DATA" as WRD
  state "DBG_WR_RESP" as WRR
  state "DBG_RD_ADDR" as RDA
  state "DBG_RD_DATA" as RDD
  [*] --> IDLE
  IDLE --> WRA: cmd 000, RnW 0
  IDLE --> RDA: cmd 000, RnW 1
  IDLE --> IDLE: cmd 001 halt, 010 resume, 011 status
  WRA --> WRD: awready
  WRD --> WRR: wready
  WRR --> IDLE: bvalid
  RDA --> RDD: arready
  RDD --> IDLE: rvalid, latch rdata
```

## Failure / Debug Story
The earlier version of this post said the first reads came back as garbage and that CDC constraints in the XDC fixed it. When I went back to the tree, the XDC did not support that story. `constraints/genesys2_gpio_led.xdc` has one `set_false_path`, and it covers the PMOD header pins `tck tms tdi trst_n`, which feed the reset gate and the JTAG stub. It does not cover the BSCANE2 TCK. The crossing that matters is handled in RTL, so the useful lessons are about the RTL and the procs that drive it.

1. **A read is two shifts, not one.** The first shift latches the read command. The data only reaches the shift register at the next CAPTURE. That is why `bscan_read` sends a second all-zero shift and prints its result. A one-shift read returns whatever the previous command left behind.
2. **The return synchroniser only moves when TCK moves.** `busy_sync_tck` and `rdata_sync_tck` are clocked by `bscan_tck`. If TCK stops between shifts, the TCK-side copy of `rdata` stops too. `bscan_shift` ends every scan with `runtest 10`, which supplies idle TCK cycles so the result can arrive before the next CAPTURE.
3. **Check busy before you trust data.** The captured word carries `busy` in bit 71. If the AXI read had not finished, the data field is stale.
4. **The bridge is the lowest-priority master.** In `axi_mux_3m1s`, master 2 only wins when neither the CPU nor DMA is asking. A core spinning on memory can delay debug accesses. `bscan_halt` does not help here: on this core `debug_req_i` is tied off, so the safest loads target memory the running program is not using.
5. **Reset is shared.** The bridge runs on `soc_rst_n`. With `RAM_BOOT_WAIT_FOR_JTAG=1` and no PMOD activity, the whole SoC, the bridge included, stays in reset and every `bscan_*` command does nothing.

**Figure 4: Triage when a BSCAN read looks wrong.**
```mermaid
flowchart TD
  A["bscan_read returns unexpected value"] --> B{"TAP ID 0x03651093<br/>seen at init?"}
  B -- No --> B1["Wrong cable or chain<br/>fix adapter and cfg first"]
  B -- Yes --> C{"Every bscan command<br/>has no effect?"}
  C -- Yes --> C1["SoC and bridge in reset<br/>check RAM_BOOT_WAIT_FOR_JTAG"]
  C -- No --> D{"Bit 71 busy set<br/>in captured word?"}
  D -- Yes --> D1["AXI not done<br/>halt core, add idle TCK, reshift"]
  D -- No --> E{"Value equals the<br/>previous read?"}
  E -- Yes --> E1["Only one shift used<br/>second zero shift captures data"]
  E -- No --> F{"Reading 0x8000_0000<br/>and always zero?"}
  F -- Yes --> F1["Memory not initialised<br/>lpddr5_init or legacy SRAM build"]
  F -- No --> G["Real data, check map<br/>docs/MEMORY_MAP.md"]
```

## What Changed

| Before | After |
|---|---|
| External JTAG probe needed for every board | Same USB cable as Vivado, `BSCANE2` USER1 |
| Debug bridge with no documented protocol | 72-bit layout in the RTL header and in `GENESYS2_JTAG_BRINGUP.md` |
| One-shift reads | `bscan_read` does a command shift plus a capture shift |
| "Fix it in the XDC" | CDC by toggle handshake plus 2-flop syncs in both directions, stable-data argument in a comment |
| GDB assumed to work on this bridge | Doc states plainly: `bscan_*` TCL procs only. `genesys2_riscv_debug.cfg` is a template for a future Debug Module |
| Same idea carried forward | The Advanced CVA6 SoC uses a real Debug Module with `dmi_jtag` (irlen 5) and riscv-openocd, via `fpga/scripts/openocd_genesys2_riscv.cfg` |

**Figure 5: Three debug paths in the tree, and which one this bitstream has.**
```mermaid
flowchart LR
  subgraph S1["Simple SoC fpga_top, synthesized"]
    P1["BSCANE2 USER1<br/>bscan_axi_dbg"] --> R1["OpenOCD TCL procs<br/>bscan_halt, bscan_load"]
  end
  subgraph S2["Template only, not in netlist"]
    P2["PULP dmi_bscane_tap<br/>USER3 dtmcs, USER4 dmi"] --> R2["genesys2_riscv_debug.cfg<br/>set_ir 0x22, 0x23, GDB"]
  end
  subgraph S3["Advanced CVA6 SoC, Flow B"]
    P3["CVA6 dm plus dmi_jtag<br/>irlen 5"] --> R3["riscv-openocd plus GDB<br/>port 3333"]
  end
  S1 -.->|"lessons carried"| S3
  S2 -.->|"needs matching RTL"| S1
```

## Repro / Checklist
From `SoC64/Archive/Simple_RISCV_System/FPGA_RTL/`:

```bash
make implement                         # bitstream: work_fpga/fpga_top.bit
openocd -f openocd/genesys2_bscan.cfg  # expects TAP 0x03651093
```

Then in the OpenOCD console:

```tcl
bscan_halt
bscan_write 0x80000000 0xdeadbeef
bscan_read  0x80000000
bscan_status
bscan_resume
```

- Confirm `SR_BITS 72` and `BSCAN_IR 0x02` in the cfg match `SR_WIDTH` and `JTAG_CHAIN(1)` in the RTL.
- Confirm the TAP ID at OpenOCD init before issuing any `bscan_*` command.
- Decide the `RAM_BOOT_WAIT_FOR_JTAG` strategy first. With the gate on, the bridge is in reset too.
- Do not rely on `bscan_halt` to stop this core. Load into memory the running program is not using. The bridge also loses arbitration to the CPU.
- Read the busy bit (bit 71) in the captured word before trusting the data field.
- Do not expect GDB on this bitstream. It has no RISC-V Debug Module.

## Lessons
1. A fabric scan bridge is a clock-domain-crossing design first and a JTAG design second. Write the CDC argument next to the code.
2. A toggle request plus a "data stable before the edge is seen" rule lets you cross a 72-bit command with only two synchronised bits.
3. A return synchroniser clocked by TCK needs TCK to run. Idle clocks after each shift are part of the protocol, not decoration.
4. Put busy in the captured word. One bit saves a whole class of "garbage read" bugs.
5. Write down which debug path a bitstream actually contains. A config file in the tree is not proof the RTL behind it was synthesized.

## CTA
If you tunnel debug through `BSCANE2`, where is your CDC argument written: in the RTL, the XDC, or only in someone's head?
