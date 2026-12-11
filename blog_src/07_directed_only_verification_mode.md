# Directed-Only Mode, Testing the Bus Without the CPU: My Experiences From The Past: Sweat To Register To Reality

**Category:** SoC Verification · **Level:** Intermediate · **Read time:** 8 min
**Related:** [01 SoC bring-up with directed tests](01-soc-bringup-directed-tests.html) · [08 MMIO vs forced signal injection](08-mmio-vs-forced-signal-injection.html) · 49 Directed-only quiesce of the core · 84 AXI-AHB slot matrix · [22 RTL vs TB vs bridge triage](22-rtl-vs-tb-vs-bridge-triage.html) · Internal: , , 

## Hook
We needed to know whether a new AHB slot decoded correctly before anyone trusted the bootrom image on the RISC-V core.
So we took the CPU off the bus and let the testbench become the CPU, on the same AXI master port the core uses.
The interconnect, the AXI-to-AHB bridge and the peripheral never knew the difference. That was the point.

## At a Glance
- **Problem:** Firmware variables (bootrom image, toolchain, core bugs) and slave-side `force` both hid interconnect and bridge bugs.
- **Root cause:** Early stimulus forced peripheral nets such as `i_dut.gpio_awvalid`, which skipped address decode, the bridge and B-channel routing.
- **Fix:** A `+DIRECTED_ONLY` plusarg that quiesces the core's AXI master, plus an `axi_lite_master_*` BFM that drives the real `core_*` port.
- **Second fix:** The core kept running in the first tree, so the BFM re-forces address and data every cycle while it waits for B or R. The later CVA6 SoC holds the core in reset instead.
- **Result:** Every `tc_*.svh` task runs through decode, bridge and slave. Batch regressions log each run as `..._DIRECTED_ONLY_<NAME>.log`.

## Context
This mode was built in the first SoC64 integration tree (a simple RV64 core SoC, now archived) and carried forward into the CVA6-based SoC. In the archived tree the testbench `tb_asic_top.sv` has three ways to run:

| Mode | Plusarg | What drives the bus | Pass/fail source |
|------|---------|---------------------|------------------|
| CPU only | `+CPU_ONLY` (+ `+CPU_ONLY_CYCLES=N`) | Core running `bootrom.hex` | GPIO marker 0xA5 / 0x5A, AHB activity counters |
| Directed only | `+DIRECTED_ONLY` | TB BFM on `core_*`, core master quiesced | `[TB][CHECK]` / `[TB][RESULT]` lines from `tc_*.svh` |
| Legacy default | none | TB BFM and a fetching core together | Same checks, but the core competes for the bus |

The two named modes are mutually exclusive: the TB calls `$fatal(1, "[TB] CPU_ONLY and DIRECTED_ONLY cannot be enabled together")`. The project README is direct about the default: plain `make simulate` "runs the directed testcase suite while the core is also fetching". Use it only when you want combined stress.

**Figure 1: Where directed-only stimulus enters the archived SoC.**
```mermaid
flowchart LR
  TB["TB BFM<br/>axi_lite_master_write/read"] -->|"force core_* (master side)"| PORT["core_* AXI master port"]
  CORE["simple_riscv_core<br/>(quiesced)"] -.->|"valids forced 0"| PORT
  PORT --> XBAR["axi_interconnect"]
  XBAR --> UART["UART 0x9000_0000"]
  XBAR --> GPIO["GPIO 0x9000_2000"]
  XBAR --> CLINT["CLINT 0x0000_4000"]
  XBAR --> PLIC["PLIC 0x0C00_0000"]
  XBAR --> BR["AXI slot 15 bridge<br/>0xA000_0000"]
  BR --> AHB["16 AHB slots"]
  AHB --> LP["slot 3 LPDDR5 CSR"]
  AHB --> DMA["slot 4 DMA CSR"]
  AHB --> AI["slot 6 xAI AI Engine"]
```

## How It Works

### 1. Quiesce the core master
In the archived TB, directed-only mode forces the core's master outputs idle before the selected testcase runs:

```systemverilog
task automatic quiesce_core_master_axi();
  begin
    force i_dut.core_awvalid = 1'b0;
    force i_dut.core_wvalid  = 1'b0;
    force i_dut.core_arvalid = 1'b0;
    force i_dut.core_awaddr  = '0;
    force i_dut.core_wdata   = '0;
    force i_dut.core_wstrb   = '0;
    force i_dut.core_wlast   = 1'b0;
    force i_dut.core_araddr  = '0;
    $display("[TB] Core AXI master quiesced for DIRECTED_ONLY mode");
    @(posedge clk);
  end
endtask
```

The sequence in the main `initial` block is: `quiesce_core_master_axi()`, then `run_selected_testcase()`, then `release_core_master_axi()`, then `tb_report_test_pass("directed")`.

### 2. The TB becomes the master
`axi_lite_master_write` in `tb_helpers.sv` drives a single-beat write on the same `core_*` port. It raises AW and W together and holds them until the interconnect returns BVALID, with a 500-cycle guard:

```systemverilog
force i_dut.core_awvalid = 1'b1;
force i_dut.core_wvalid  = 1'b1;
guard = 0;
while (!(i_dut.core_bvalid)) begin
  force i_dut.core_awaddr  = addr_i;   // re-forced every cycle
  force i_dut.core_wdata   = data_i;
  force i_dut.core_wstrb   = strb_i;
  force i_dut.core_wlast   = 1'b1;
  @(posedge clk);
  guard++;
  if (guard > 500) begin
    axi_lite_master_release_write_forces();
    $fatal(1, "[TB] axi_lite_master_write B timeout ...");
  end
end
```

The read side does the same with `core_arvalid` and re-forces `core_araddr` until RVALID. Peripheral wrappers (`gpio_write`, `uart_write`, `clint_write`, `plic_write`, `lpddr5_behav_init`, the DMA helpers) all call this BFM with a system base address. The header of `tb_helpers.sv` states the rule: "they do NOT force i_dut.gpio_* or i_dut.uart_* slave ports."

| Element | Value in the archived tree | Why it matters |
|---------|---------------------------|----------------|
| BFM burst shape | `awlen=0`, `awsize=3'b011`, `awburst=INCR`, `awid=0` | Single 64-bit beat, the same shape every time |
| B/R wait guard | 500 cycles, then `$fatal` | A wedged slave fails loudly with the slave handshake state in the message |
| Post-B settle | `repeat (2) @(posedge clk)` | Lets lite slaves such as the UART loopback settle |
| Mode selection | `+DIRECTED_ONLY` at run time, `+define+TESTCASE_<NAME>` at compile time | One testcase task is selected per build |

### 3. Testcase selection
All `tc_*.svh` files are `include`d into `tb_asic_top.sv`. The `+define+$(TESTCASE)` flag (from `TESTCASE_DEFINE_FLAG` in `ASIC_RTL/Makefile`) picks which task `run_selected_testcase()` calls. With no define, the TB falls back to `TESTCASE_ALL`.

**Figure 2: Directed-only run sequence in the archived TB.**
```mermaid
sequenceDiagram
  participant MK as make simulate-directed-only
  participant TB as tb_asic_top
  participant CORE as core_* master port
  participant IC as axi_interconnect
  participant SL as Slave (GPIO, UART, bridge)
  MK->>TB: +DIRECTED_ONLY and +define+TESTCASE_X
  TB->>CORE: quiesce_core_master_axi (valids 0)
  TB->>CORE: axi_lite_master_write (AW+W valid)
  CORE->>IC: AW, W
  IC->>SL: decoded AW, W
  loop until BVALID or 500 cycles
    TB->>CORE: re-force awaddr, wdata, wstrb
  end
  SL-->>IC: B response
  IC-->>CORE: core_bvalid, core_bresp
  TB->>CORE: drop valids, release forces
  TB->>CORE: release_core_master_axi
  TB->>MK: [TB][RESULT] line in DIRECTED_ONLY log
```

## Failure / Debug Story
The first version quiesced only the valids and assumed that was enough. It was not, because in the archived tree the core is not held in reset during directed-only runs. It keeps executing, and its `always_comb` master outputs keep moving. `axi_lite_master_write` also releases its forces after each beat, so between and during transactions the TB and a live core could both influence the master port.

The symptom showed up on the wide checks first. The DRAM slot-matrix writes are full 64-bit beats, and they could be corrupted while the BFM waited for B. The fix is documented in `docs/ARCHITECTURE.md`: with `+DIRECTED_ONLY`, the TB "quiesces master valids, parks addr/data between transactions, and re-forces address/data each cycle during B/R waits so the running core's always_comb master outputs do not corrupt wide writes".

A second issue came from the interconnect. While the core is quiesced, `axi_interconnect` may not route `master_bready` to the slave that is completing. The RTL gained "orphan B completion": if slave *k* asserts BVALID and the B mux target is not *k*, `slave_k_bready` is still raised so the slave can finish.

The CVA6 SoC took the cleaner route. `soc64_soc_testbench_top.sv` forces `core_hold_rst` before `rst_n` rises, so the core never issues a ROM fetch. The comment explains why: an id=0 ROM fetch "occupies UniqueIds=0 and wedges later TB GPIO/UART/CLINT beats". `ndmreset_n` stays high so the ROM, GPIO and crossbar stay alive, and the debug master and DMA master are parked too.

**Figure 3: Why a quiesced-but-running core still corrupted wide writes.**
```mermaid
flowchart TD
  A["+DIRECTED_ONLY: valids forced 0"] --> B{"Is the core held in reset?"}
  B -->|"No (archived tree)"| C["Core keeps executing<br/>always_comb drives core_awaddr, core_wdata"]
  C --> D["BFM asserts AW+W, waits for B"]
  D --> E{"addr and data re-forced each cycle?"}
  E -->|"No"| F["Core outputs leak onto the port<br/>64-bit DRAM writes corrupted"]
  E -->|"Yes"| G["Beat stays stable until BVALID"]
  B -->|"Yes (CVA6 SoC: core_hold_rst)"| H["No ROM fetch, no id=0 slot taken"]
  H --> G
  G --> I["Slave completes B<br/>orphan B completion covers mismatched route"]
```

## What Changed

| Aspect | Before | After |
|--------|--------|-------|
| Stimulus entry | `force` on peripheral nets (`i_dut.gpio_awvalid`, `i_dut.uart_wdata`) | `axi_lite_master_*` on `core_*` only |
| Path covered | Peripheral RTL | Decode, interconnect, AXI-to-AHB bridge, slave, B/R routing |
| Core during directed tests | Fetching and competing | Valids quiesced; addr/data parked and re-forced (archived); held in reset (CVA6 SoC) |
| Testcase dependency on bootrom | Implicit | None; README says the image is "usually irrelevant to pass/fail" in directed-only runs |
| Regression | Manual per test | `directed-regress` loops over every non-xAI `tc_*.svh`; xAI tests via `xai-directed-regress` |

**Figure 4: Directed regression flow in the archived tree.**
```mermaid
flowchart LR
  L["list_directed_regress_tests.py<br/>tc_*.svh minus tc_xai*"] --> R["make directed-regress"]
  R --> C1["clean-work"]
  C1 --> S["simulate-directed-only<br/>TESTCASE=TESTCASE_NAME"]
  S --> LOG["tb_asic_top_SIM_DIRECTED_ONLY_NAME.log"]
  LOG --> P{"TEST PASS or TEST FAIL marker"}
  P --> SUM["regress-summary-directed<br/>directed_regress_summary.txt"]
  X["XAI_VISION_REGRESS_TESTS (13)"] --> XR["make xai-directed-regress"]
  XR --> R
```

In the archived tree there are 31 `tc_*.svh` files. 13 of them are xAI tests, which leaves 18 in the default directed list.

## Repro / Checklist
Commands from the archived tree (`SoC64/Archive/Simple_RISCV_System/ASIC_RTL`):

```bash
cd ASIC_RTL
make simulate-directed-only SIMULATOR=VERILATOR TESTCASE=TESTCASE_AXI_AHB_SLOT_MATRIX
make directed-regress SIMULATOR=VERILATOR
make regress-summary-directed
make simulate-directed-only TESTCASE=TESTCASE_XAI_VISION_CFG XAI_VISION=1
```

- Confirm `[TB] DIRECTED_ONLY mode enabled` and `[TB] Core AXI master quiesced for DIRECTED_ONLY mode` in the log.
- Check that no testcase forces a peripheral port. `ASIC_Simulation/README.md` states that none remain.
- In waves, probe `i_dut.core_awvalid`, `core_wvalid`, `core_awaddr` and the interconnect `slaveN_*` nets, not only `gpio_*` or `uart_*`.
- Run `TESTCASE_AXI_AHB_SLOT_MATRIX` before you integrate any new AHB slot.
- If a CSR passes in directed mode and fails from CPU firmware, both runs shared the decode and bridge path. Look at what differs: the firmware, or the CPU's access shape. The BFM always sends 64-bit beats with explicit strobes, while a CPU `sw` or `sb` sends narrower strobes.

## Lessons
1. Inject at the master, never at the slave. A master-side BFM tests decode, bridge and response routing at no extra cost.
2. "Quiesced" has to mean the master port cannot change. Forcing valids low is not enough while the core keeps running. Either park and re-force addr/data, or hold the core in reset.
3. Hold the core before reset deasserts. On the CVA6 crossbar, a single early ROM fetch with `UniqueIds=0` was enough to wedge later TB beats.
4. Give every BFM wait a guard, and make the `$fatal` message print the slave handshake state. A timeout that names `gpio_aw`, `gpio_w` and `gpio_bvalid` saves a waveform session.
5. Make the mode explicit and exclusive. A `$fatal` on `+CPU_ONLY` plus `+DIRECTED_ONLY` stops a confusing hybrid run before it starts.
6. Directed-only mode deliberately ignores CPU behaviour so that it can tell you the truth about interconnect behaviour. Treat its result as evidence about the bus, not about firmware.

## CTA
Before you write firmware for a new peripheral, write a 20-line `tc_*.svh` task that drives it through the core master port. If that fails, the firmware would have failed too, and been much harder to debug.
