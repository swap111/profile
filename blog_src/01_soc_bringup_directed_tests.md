# How We Brought Up a Custom RISC-V SoC with Directed Tests: My Experiences From The Past: Sweat To Register To Reality

**Category:** SoC Bring-Up / Verification · **Level:** Intermediate · **Read time:** 8 min
**Related:** [02 AXI-to-AHB lane bug](02-axi-ahb-lane-bug-debug.html) · [03 False-pass testbenches](03-false-pass-testbench-lessons.html) · [07 Directed-only verification mode](07-directed-only-verification-mode.html) · 84 AXI/AHB slot matrix

## Hook
Our first meaningful green on the SoC was not a CPU booting anything. It was five bytes (`"HBUAR"`) through the AHB UART in slot 1 and five GPIO patterns (`0x11` to `0x55`) through the AHB GPIO in slot 2.
The testbench drove them as an AXI master on the core's own port. No firmware, no linker script, no interrupts. That narrow win was the floor everything else stood on.

## At a Glance
- **Problem:** with a new core, a new interconnect, a 64-to-32-bit bridge and new peripherals all arriving at once, a failing firmware test could not tell you which layer was wrong.
- **Root cause of the confusion:** the CPU and the testbench were competing for the same bus, and early pass messages were ad-hoc `$display` lines that the regression parser could not classify.
- **Fix:** a `simulate-directed-only` mode that quiesces the core's AXI master, drives the real path with `axi_lite_master_write/read`, checks every beat with fatal checkers, and ends with one structured `[TB][RESULT] TEST PASS: <name>` line.
- **Result:** one directed testcase (`TESTCASE_AHB_UART_GPIO_SLOTS`) became the first bus sanity check before any CPU regression. The archived Simple RISC-V tree ended with 31 directed `tc_*.svh` files and 31 CPU `test_*.c` programs. The same idea carried into the CVA6-based tree, which has 82 directed testcases.

## Context
This work happened in the first SoC64 tree: a small RV64I core (`simple_riscv_core`) plus the SoC fabric. That tree has since been archived under `SoC64/Archive/Simple_RISCV_System`. The newer CVA6 tree reuses the same bring-up approach.

The CPU reaches peripherals through a 64-bit AXI interconnect. AXI slot 15 is an AXI-to-AHB bridge whose window `0xA000_0000`–`0xA000_FFFF` is cut into 16 AHB slots of 4 KiB each (`AHB_SLOT_BASE(n) = 0xA000_0000 + n * 0x1000`).

| AHB slot | Base address  | Block                 | Source of truth |
|----------|---------------|-----------------------|-----------------|
| 1        | `0xA000_1000` | AHB UART              | `test_api_methods_common.h` (`AHB_UART_BASE`) |
| 2        | `0xA000_2000` | AHB GPIO              | `AHB_GPIO_BASE` |
| 3        | `0xA000_3000` | LPDDR5 CSR            | `LPDDR5_CSR_BASE`, README map |
| 4        | `0xA000_4000` | DMA CSR               | `DMA_CSR_BASE` |
| 5        | `0xA000_5000` | Vision pipeline CSR   | `AHB_VISION_BASE` (only with `ENABLE_XAI_VISION`) |
| 6        | `0xA000_6000` | AI engine CSR         | `AHB_AON_BASE` (only with `ENABLE_XAI_VISION`) |

There are also directly attached AXI-Lite peripherals: boot ROM at `0x0000_0000`, CLINT from `0x0000_4000`, PLIC at `0x0C00_0000`, AXI UART at `0x9000_0000` and AXI GPIO at `0x9000_2000`. Three masters share the bus through `axi_mux_3m1s`: the core (m0), the DMA (m1) and the debug port (m2).

**Figure 1: Where the directed test lives: TB-driven core port, AXI fabric, slot-15 bridge, AHB slots.**

```mermaid
flowchart TB
  TB["Testbench tasks<br/>axi_lite_master_write / read<br/>(force on core_* port)"]
  CORE["simple_riscv_core<br/>(AXI master quiesced in DIRECTED_ONLY)"]
  DMA["simple_dma (m1)"]
  DBG["debug port (m2)"]
  MUX["axi_mux_3m1s"]
  XBAR["axi_interconnect<br/>64-bit AXI"]
  ROM["Boot ROM<br/>0x0000_0000"]
  AXIP["AXI UART 0x9000_0000<br/>AXI GPIO 0x9000_2000"]
  DRAM["LPDDR5 behavioural DRAM<br/>0x8000_0000"]
  BR["axi_to_ahb_bridge<br/>AXI slot 15<br/>0xA000_0000 window"]
  AHB["ahb_interconnect_16<br/>16 slots x 4 KiB"]
  S1["Slot 1: ahb_uart<br/>0xA000_1000"]
  S2["Slot 2: ahb_gpio<br/>0xA000_2000"]
  S34["Slots 3-4: LPDDR5 CSR, DMA CSR"]
  S56["Slots 5-6: Vision CSR, AI engine CSR<br/>(ENABLE_XAI_VISION)"]
  TB --> MUX
  CORE -. "held idle" .-> MUX
  DMA --> MUX
  DBG --> MUX
  MUX --> XBAR
  XBAR --> ROM
  XBAR --> AXIP
  XBAR --> DRAM
  XBAR --> BR
  BR --> AHB
  AHB --> S1
  AHB --> S2
  AHB --> S34
  AHB --> S56
```

## How It Works
The `ASIC_RTL/Makefile` target wraps the generic `simulate` target and adds one plusarg:

```make
simulate-directed-only:
	$(MAKE) simulate SIM_LOG_TAG=DIRECTED_ONLY_$(DIRECTED_LOG_SUFFIX) \
	  SIM_REPRO_TARGET=simulate-directed-only SIM_RUN_MODE=directed-only \
	  SIM_RUN_PLUSARGS="+DIRECTED_ONLY $(filter-out +DIRECTED_ONLY,$(SIM_PLUSARGS))"
```

In `tb_asic_top.sv` the run modes are decided once, after plusarg parsing:

- `+CPU_ONLY` and `+DIRECTED_ONLY` together is a `$fatal` ("cannot be enabled together").
- Reset is held for 100 cycles, then 10 settle cycles.
- In directed-only mode the TB calls `quiesce_core_master_axi()`. It forces `core_awvalid`, `core_wvalid` and `core_arvalid` low and zeroes address, data and strobes. Then it runs the testcase that the `TESTCASE_*` define selects. Afterwards it releases the forces and calls `tb_report_test_pass("directed")`.
- With neither plusarg, the legacy `make simulate` runs directed tasks *while the core still fetches*. That is useful as stress, but not for deterministic debug.

The directed AXI helpers do not poke the peripheral ports. They force the core's own AXI master signals, so every access really crosses the mux, interconnect, bridge and AHB decoder. The helper header says so directly: "they do NOT force i_dut.gpio_* or i_dut.uart_* slave ports." Each write holds AW and W together and waits for `BVALID`, with a 500-cycle guard that `$fatal`s on timeout.

The canonical smoke test, `ASIC_Simulation/testcases/tc_ahb_uart_gpio_slots.svh`, condensed:

```systemverilog
uart_base = 64'hA000_1000; // AHB slot 1
gpio_base = 64'hA000_2000; // AHB slot 2
// UART: write "H","B","U","A","R" then read back each byte
axi_lite_master_write(uart_base + 64'h0, {56'h0, uart_pat[i]}, 8'hFF, resp);
tb_check_axi_ok($sformatf("AHB UART write probe %0d", i), resp);
axi_lite_master_read(uart_base + 64'h0, rd_data, resp);
tb_check_u8_fatal(..., tb_axi_rdata_byte(rd_data, 3'h0), uart_pat[i]);
// GPIO: OE=0xFF at +0x4, then DATA at +0x0, IN readback at +0x8
axi_lite_master_write(gpio_base + 64'h4, 64'h0000_0000_0000_00FF, 8'hFF, resp);
axi_lite_master_write(gpio_base + 64'h0, {56'h0, gpio_pat[i]}, 8'hFF, resp);
axi_lite_master_read(gpio_base + 64'h8, rd_data, resp);
```

| Item | Value | Where |
|------|-------|-------|
| UART probes | `"H" "B" "U" "A" "R"`, 5 write/read pairs | `tc_ahb_uart_gpio_slots.svh` |
| GPIO probes | `0x11, 0x22, 0x33, 0x44, 0x55` | same |
| GPIO registers | DATA `+0x0`, OE `+0x4`, IN `+0x8` | same |
| Per-beat checks | `tb_check_axi_ok` (expects `2'b00`), `tb_check_u8_fatal` | `tb_helpers.sv` |
| Final marker | `[TB][RESULT] TEST PASS: directed` | `tb_report_test_pass` |
| Log file | `ASIC_Simulation/artifacts/tb_asic_top_VERILATOR_DIRECTED_ONLY_AHB_UART_GPIO_SLOTS.log` | `SIM_LOG_TAG` |

**Figure 2: One directed UART probe, from testbench task to AHB slave and back.**

```mermaid
sequenceDiagram
  participant TB as TB task
  participant CP as core_* port (forced)
  participant X as axi_interconnect
  participant B as axi_to_ahb_bridge
  participant U as ahb_uart slot 1
  TB->>CP: force AW+W addr 0xA000_1000 data H strb 0xFF
  CP->>X: AW and W valid together
  X->>B: route to AXI slot 15
  B->>U: AHB address phase then data phase
  U-->>B: HREADY and HRESP OKAY
  B-->>CP: BVALID with BRESP OKAY
  TB->>TB: tb_check_axi_ok write probe
  TB->>CP: force AR addr 0xA000_1000
  CP->>B: AR via interconnect
  B->>U: AHB read
  U-->>B: HRDATA loopback byte
  B-->>CP: RVALID with RDATA
  TB->>TB: tb_check_u8_fatal byte 0 equals H
```

## Failure / Debug Story
The early failures were rarely in the RTL block we were staring at. Two classes stood out.

**1. A testcase-order failure that looked like an RTL bug.** In one early run the UART probes passed but GPIO readback returned `0x00` on the first iteration. The waveform showed the DATA write landing at `gpio_base + 0x0` and the read at `+0x8` (IN). Output-enable had not been set first. The fix was in the stimulus, not the GPIO: the current testcase writes OE (`+0x4` = `0xFF`) once before the pattern loop.

**2. A pass the parser could not see.** The testcase prints `[PASS] AHB UART/GPIO slot test completed`, but that is an ad-hoc string. The regression flow needs the structured `[TB][RESULT] TEST PASS` line. The TB now emits that line itself after the testcase returns. Every data check inside the testcase is fatal, so the final line is reached only if all of them passed.

A third pitfall came from the history: AXI byte lanes. A full-width store (`wstrb = 0xFF`) to an AHB peripheral uses only the low 32-bit lane in the bridge. A 32-bit store at `+0x4` arrives as an aligned address with `wstrb = 0xF0`. A directed test that ignores this can "pass" against a TB model and still disagree with real CPU stores. Article 02 tells that story.

**Figure 3: Triage loop: which layer failed?**

```mermaid
flowchart TD
  A["Directed test fails"] --> B{"tb_check_axi_ok failed?"}
  B -- "BRESP or RRESP not OKAY" --> C["Decode or bridge problem:<br/>check AXI slot 15 and AHB slot select"]
  B -- "no" --> D{"B or R timeout fatal?"}
  D -- "yes" --> E["Handshake problem:<br/>check BVALID, RVALID path and quiesce forces"]
  D -- "no" --> F{"tb_check_u8_fatal mismatch?"}
  F -- "yes" --> G{"Stimulus order correct?<br/>(OE before IN readback)"}
  G -- "no" --> H["Fix the testcase"]
  G -- "yes" --> I["Byte-lane or slave data problem:<br/>compare wstrb and rdata lane on waveform"]
  F -- "no" --> J{"TEST PASS line in log?"}
  J -- "no" --> K["Reporting problem:<br/>parser will show UNKNOWN"]
  J -- "yes" --> L["Green: move to CPU test of same slot"]
```

## What Changed

| Area | Before | After |
|------|--------|-------|
| Bus ownership | Directed tasks ran while the core fetched (legacy `make simulate`) | `+DIRECTED_ONLY` quiesces the core master. `+CPU_ONLY` and `+DIRECTED_ONLY` are mutually exclusive (`$fatal`) |
| Stimulus path | Easy temptation: force peripheral ports | Force only the core's AXI port, so mux, interconnect, bridge and AHB decode are all exercised |
| Checks | `$display` with `[PASS]` | `tb_check_axi_ok` + `tb_check_u8_fatal` at every beat |
| Result line | Ad-hoc string per test | `[TB][RESULT] TEST PASS: directed` emitted by the TB |
| Rebuild per test | Risk of a stale Verilator binary with the wrong `TESTCASE_*` define | `directed-regress` runs `clean-work simulate-directed-only` per testcase |
| Firmware dependency | CPU runs need a staged `bootrom.hex` | Directed checks never read firmware results. The Makefile still stages a matching bootrom for the slot-matrix and UART/GPIO testcases, so one `TESTCASE_*` define fits both modes |

**Figure 4: Bring-up ladder: the directed floor before CPU regressions.**

```mermaid
flowchart LR
  D1["Directed:<br/>AHB_UART_GPIO_SLOTS"] --> D2["Directed:<br/>AXI_AHB_SLOT_MATRIX"]
  D2 --> D3["Directed:<br/>LPDDR5, DMA, CLINT, PLIC"]
  D3 --> R1["make directed-regress<br/>+ regress-summary-directed"]
  R1 --> C1["CPU: stage ahb_uart_gpio_slots<br/>simulate-cpu-only"]
  C1 --> C2["make cpu-regress<br/>+ regress-summary-cpu"]
  C2 --> X1["xAI: xai-directed-regress<br/>XAI_VISION=1"]
```

## Repro / Checklist
From the archived tree root (`SoC64/Archive/Simple_RISCV_System`):

```bash
# Single directed run (fastest bus sanity check)
make -C ASIC_RTL simulate-directed-only SIMULATOR=VERILATOR \
  TESTCASE=TESTCASE_AHB_UART_GPIO_SLOTS SIM_PLUSARGS="+NO_VCD"

# Whole directed list (tc_*.svh minus tc_xai*), then the summary
make -C ASIC_RTL directed-regress
make -C ASIC_RTL regress-summary-directed

# Same slot from the CPU side
make -C ./software/testcases/simple_core_cpu_tests TEST=ahb_uart_gpio_slots stage
make -C ./ASIC_RTL simulate-cpu-only SIMULATOR=VERILATOR \
  TESTCASE=TESTCASE_AHB_UART_GPIO_SLOTS CPU_ONLY_CYCLES=200000
```

- [ ] Log shows `[TB] DIRECTED_ONLY mode enabled` and `[TB] Core AXI master quiesced for DIRECTED_ONLY mode`.
- [ ] Every probe has a `[TB][CHECK] ... PASS` line (unless `+QUIET_CHECKS`).
- [ ] Log ends with `[TB][RESULT] TEST PASS: directed`, and `directed_regress_summary.txt` says `OVERALL: PASS`.
- [ ] Slot decode matches the header: UART `0xA000_1000`, GPIO `0xA000_2000`.
- [ ] GPIO OE is written before reading IN.
- [ ] Only after this is green: stage firmware and run the CPU version of the same slot test.

## Lessons
1. **Take the CPU off the bus before blaming the bus.** Quiescing the core master turns "something is wrong" into a two-party conversation between the TB and the fabric.
2. **Drive the real master port, not the slave.** Forcing a peripheral's inputs proves the peripheral and nothing else. Forcing the core port proves the interconnect, bridge and decode too.
3. **One testcase, two modes.** The same `TESTCASE_AHB_UART_GPIO_SLOTS` define selects the directed task and the staged CPU program. When one passes and the other fails, the difference is your bug.
4. **Fail at the beat, not at the end.** Fatal checks on every response and every byte make the last line meaningful.
5. **A pass the parser cannot read is not a pass.** Emit one structured result line per run.
6. **Rebuild per testcase.** A define-selected testbench plus a cached binary is a quiet way to run the wrong test.

## CTA
Pick one peripheral window on your map. Write five write/read probes through the real master path, with a fatal check on each response and each byte. Get that green before you enable a single firmware regression. What was your first "real" green on a new SoC?
