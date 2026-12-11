# Tests That Actually Catch Integration Bugs: A SoC64 Case Study: My Experiences From The Past: Sweat To Register To Reality

**Category:** SoC Verification / Regression Strategy · **Level:** Intermediate · **Read time:** 9 min
**Related:** [01 Directed-test bring-up](01-soc-bringup-directed-tests.html) · [02 AXI-AHB lane bug](02-axi-ahb-lane-bug-debug.html) · [03 False-pass testbench lessons](03-false-pass-testbench-lessons.html) · [22 RTL vs TB vs bridge triage](22-rtl-vs-tb-vs-bridge-triage.html) · 84 AXI-AHB slot matrix · 112 DMA DRAM enable gate negative · 50 Thirty-one directed tests

## Hook
The AI engine's own testbench was green. The SoC directed test of the same CSRs was green too. Then the CPU wrote `CTRL`, `CFG0` and `TARGET` and read back zero.
Between mid-May and mid-July 2026, almost every real bug we fixed in the SoC64 bring-up sat on a seam: interconnect, bridge, slave strobe, core handshake, or build flow. None of them sat inside an IP block.

## At a Glance
- **Problem:** block-level and "directed" tests passed while CPU-driven traffic failed. The tests bypassed the path where the bugs lived.
- **Root cause:** the bugs were in the joins: AXI routing under decoupled AW/W timing, GPIO and AHB decode for 8-byte-aligned CPU stores, a 64-to-32 bridge that ignored `wstrb`, a core that did not present AW and W together, and a stale boot ROM image.
- **Fix:** tests that cross each seam through the real master port, with an exact expectation per slot. Add a route monitor that `$fatal`s when the RTL decode disagrees with the TB's model of the map. Add negative tests that must see an error.
- **Result:** the archived Simple RISC-V tree carries 31 directed tests (18 base and 13 xAI). The CVA6-based tree carries 82, auto-discovered from `testcases/directed/tc_*.svh`.

## Context
SoC64 puts a 64-bit RISC-V core on an AXI interconnect with 16 slots. Slots 0 to 5 are boot ROM, CLINT, PLIC, LPDDR5 DRAM, UART and GPIO. Slots 6 to 14 are reserved windows that must answer `SLVERR`. Slot 15 is an AXI-to-AHB bridge into `ahb_interconnect_16`, whose 16 AHB slots hold the AHB UART, GPIO, LPDDR5 and DMA CSRs, and (with `XAI_VISION=1`) the vision and AI engine blocks.

Each arrow in that picture is a place where two teams' assumptions meet. The IP benches test the boxes. The directed SoC tests are supposed to test the arrows.

**Figure 1: The seams that produced real bugs.**

```mermaid
flowchart LR
  CORE["simple_riscv_core<br/>64-bit AXI master"] -- "seam 1: AW and W timing" --> XBAR["axi_interconnect<br/>16 slots"]
  XBAR -- "seam 2: W, B, R routing" --> S03["Slots 0-3<br/>ROM, CLINT, PLIC, DRAM"]
  XBAR --> GPIO["Slot 5: gpio.sv"]
  XBAR --> RSV["Slots 6-14<br/>reserved, SLVERR"]
  XBAR -- "seam 3: 64 to 32 lanes" --> BR["Slot 15: axi_to_ahb_bridge"]
  BR --> AHB["ahb_interconnect_16"]
  AHB -- "seam 4: slave strobe" --> AI["Slot 6: ahb_lite_ai_ctrl"]
  AHB --> UG["Slots 1-2: AHB UART, GPIO"]
  ROM["bootrom.hex staging"] -- "seam 5: build flow" --> S03
  CORE -- "seam 3b: aligned stores" --> GPIO
```

## How It Works
**Auto-discovery keeps the list honest.** `scripts/list_directed_regress_tests.py` turns every `tc_*.svh` into an upper-case name, and `directed-regress` runs each one as `TESTCASE=TESTCASE_<NAME>`. In the archived tree the script skips `tc_xai*`. Those 13 run through a separate `xai-directed-regress` target with `XAI_VISION=1`. In the CVA6-based tree the script lists all 82.

**The slot matrix gives every slot an exact expectation.** `tc_axi_ahb_slot_matrix.svh` makes five probes per slot through the core's AXI port:

| Region | Probe | Expected |
|--------|-------|----------|
| AXI slot 0 (boot ROM) | read `0x0 + i*8` | `OKAY`, data non-zero and not X |
| AXI slot 1 (CLINT) | write/read MSIP window `0x4000 + i*8` | `OKAY`, bit 0 round-trips |
| AXI slot 2 (PLIC) | write/read priority `0x0C00_0000 + (i+1)*4` | `OKAY`, value round-trips |
| AXI slot 3 (DRAM) | write/read `0x8000_0000 + i*8` after init | 64-bit value round-trips |
| AXI slots 4, 5 (UART, GPIO) | byte patterns (GPIO OE written first) | low byte round-trips |
| AXI slots 6-14 | `0x9000_3000 + (slot-6)*0x1000 + i*8` | `SLVERR` on write and read, read data zero |
| AXI slot 15 to AHB slots 0-15 | `0xA000_0000 + slot*0x1000 + i*8` | `OKAY` on slots 1-4, `SLVERR` elsewhere, plus decoded `last_sel_idx_q == slot` |

The last row matters most. The test checks the response, and it also checks which AHB slave the interconnect selected. It reads the sticky `last_sel_idx_q`, because `HADDR` and the live select are only valid during the address phase.

**The route monitor catches disagreements as they happen.** `tb_asic_top.sv` watches every AW and AR handshake. It computes the expected slot from the TB's copy of the map (`tb_axi_slot_by_addr`) and compares it with the slot that actually handshook:

```systemverilog
if (aw_hs_count > 1)
  $fatal(1, "[FAIL] AW routed to multiple AXI slots: addr=0x%016x hs_count=%0d", ...);
if (exp_aw_slot >= 1 && exp_aw_slot <= 15 && aw_hs_slot != exp_aw_slot)
  $fatal(1, "[FAIL] AW route mismatch: addr=0x%016x exp_slot=%0d got_slot=%0d", ...);
```

`+VERBOSE_AXI_MON` prints every routed transaction. The cost of a decode mismatch drops from a hang in a 7,000,000-cycle CPU run (`CPU_REGRESS_CYCLES ?= 7000000`) to a fatal on the first bad handshake.

**Negative tests prove the guard exists.** `tc_dma_dram_enable_gate.svh` starts a DMA into DRAM before LPDDR5 init and requires `DONE|ERR_DRAM` (`0x12`). It then runs `lpddr5_behav_init()`, repeats the same transfer and requires a clean `DONE` (`0x2`). `tc_dma_addr_err.svh` uses a boot-ROM source and requires `DONE|ERR_ADDR` (`0xA`) with the destination unchanged.

**Figure 2: Directed test mix in the archived tree (31 tests).**

```mermaid
pie showData
  title "Archived SoC64 directed tests by seam"
  "Bus and decode (slot matrix x3, AHB UART/GPIO)" : 4
  "DMA and DRAM (incl. 2 negative)" : 6
  "Peripherals and IRQ (GPIO, UART, CLINT, PLIC, stress)" : 5
  "Boot ROM, SRAM, sanity" : 3
  "xAI vision and AI engine" : 13
```

## Failure / Debug Story
The git history of the bring-up reads like a list of seams:

| Date (2026) | Symptom | Seam | What the fix did |
|-------------|---------|------|------------------|
| 14 May | Transactions reaching the wrong target under decoupled timing | AXI interconnect, W/B/R routing | Latch the AW/AR-selected slot for W, B and R. Stop default address fan-out to unselected slaves. Add the route monitors |
| 21 May | GPIO registers wrong from the CPU, right from the TB | 8-byte-aligned CPU stores into `gpio.sv` | Decode DATA/OE/IN from `awaddr` plus the lowest `wstrb` lane. Keep explicit byte addresses for directed writes |
| 25 May | CPU `ahb_uart_gpio_slots` failing | Build flow | Stage the boot ROM explicitly in `simulate` and `run-cpu-only` |
| 26 May | CPU readback of AI CSRs is zero, directed test passes | Bridge `wstrb` and slave strobe | Reconstruct the write lane from `wstrb`, mux reads by `addr[2]`, register the slave strobe (see [02](02-axi-ahb-lane-bug-debug.html)) |
| 17 Jun | CPU writes on the AHB path show zero | Core handshake | Assert AXI AW and W together in `simple_riscv_core` |
| 14 Jul | CLINT directed hangs (CVA6 tree) | Orphan AW after held writes | Require AW+W together in the CLINT interface. Align crossbar IDs with stock Ariane |

The 26 May bug is the one that changed how we write tests. `INTEGRATION.md` recorded it plainly: the CSR checks "pass in the directed testcase (which uses a direct AHB BFM) but fail in the CPU testcase (which goes through the full bus path)". The directed test was correct and still useless for this bug, because it never crossed the bridge. After the fix, the TB's `xai_ai_csr_write` goes through the core AXI port with lane-aware strobes, the same way the CPU does.

The 21 May bug shows the other half of the lesson. The directed GPIO test used explicit byte addresses, and the CPU's compiler emitted 8-byte-aligned stores with strobes. Same register, two access shapes. Only one of them had been tested.

**Figure 3: Which test found which seam.**

```mermaid
flowchart LR
  T1["CPU tests, full bus path"] --> B1["Bridge ignores wstrb<br/>26 May"]
  T1 --> B2["Core AW and W not together<br/>17 Jun"]
  T1 --> B3["GPIO aligned-store decode<br/>21 May"]
  T2["Directed regress plus route monitor"] --> B4["Decoupled W, B, R routing<br/>14 May"]
  T3["CPU_ONLY run with staged ROM"] --> B5["Stale bootrom.hex<br/>25 May"]
  T4["Directed CLINT tests, CVA6 tree"] --> B6["Orphan AW after held writes<br/>14 Jul"]
  T5["Directed test via direct AHB BFM"] -. "missed" .-> B1
```

## What Changed

| Area | Before | After |
|------|--------|-------|
| xAI CSR directed access | Direct AHB BFM on the slave | Core AXI master port, lane-aware `wstrb` |
| Routing visibility | Hang or wrong data later | `$fatal` on multi-slot handshake or route mismatch |
| AHB decode check | Response code only | Response code plus `last_sel_idx_q == slot` |
| Reserved slots | Untested | Must return `SLVERR` and zero data |
| DMA safety rules | Happy path only | Negative tests require `ERR_DRAM` / `ERR_ADDR` |
| Test inventory | Hand-maintained list | `list_directed_regress_tests.py` over `tc_*.svh` |
| Known untested seam | Not listed | `OPEN_TASKS.md`: "wire xAI completion to PLIC to handler (Phase 2)" |

**Figure 4: The seam checklist we now apply to any new block.**

```mermaid
flowchart TD
  A["New block on the SoC"] --> B{"Reached through which master and bridge?"}
  B --> C["Directed test through the real master port<br/>not a BFM on the slave"]
  C --> D["CPU test with the compiler's real access shape"]
  D --> E{"Mixed-width path?"}
  E -- "yes" --> F["Probe one register at addr bit 2 = 0<br/>and one at addr bit 2 = 1"]
  E -- "no" --> G["Decode check: response plus selected slave"]
  F --> G
  G --> H["Negative test: illegal access must error"]
  H --> I["Repeat 10 rounds for sticky or counter bugs"]
  I --> J{"IRQ output?"}
  J -- "yes" --> K["Test the IRQ at the PLIC, not only the local pin"]
  J -- "no" --> L["Add tc_*.svh, auto-discovered"]
  K --> L
```

## Repro / Checklist
Archived tree, from `SoC64/Archive/Simple_RISCV_System`:

```bash
python3 scripts/list_directed_regress_tests.py          # 18 base names
make -C ASIC_RTL simulate-directed-only TESTCASE=TESTCASE_AXI_AHB_SLOT_MATRIX \
  SIM_PLUSARGS="+VERBOSE_AXI_MON"
make -C ASIC_RTL directed-regress
```

CVA6-based tree, from `SoC64/Advanced_RISCV_System/soc`:

```bash
make list-directed-tests
make simulate-directed-only TESTCASE=TESTCASE_DMA_DRAM_ENABLE_GATE
make directed-regress
```

- [ ] Every new slot gets a probe whose expected response and data are exact, including `SLVERR` for holes.
- [ ] Every mixed-width register path gets one probe at `addr[2] = 0` and one at `addr[2] = 1`.
- [ ] At least one directed test per block goes through the real master port, and one CPU test uses compiled stores.
- [ ] Every safety rule (DRAM gate, region limits, ROM blocking) has a test that must see the error bit.
- [ ] Multi-iteration tests (`N_GPIO_ITERS = 10` in `tc_gpio_control`) for sticky state and counters.
- [ ] Keep a written list of seams you do not test yet.

## Lessons
1. **Integration bugs live in the joins.** In this bring-up, every fix in the table above touched an interconnect, a bridge, a slave interface, a core handshake or the build flow.
2. **A test that bypasses the seam cannot find the seam's bug.** The direct-BFM CSR test was right and irrelevant to the bridge bug.
3. **Test the access shape, not just the address.** The same GPIO register failed for 8-byte-aligned stores with strobes and passed for byte addresses.
4. **Expect exact outcomes everywhere, including holes.** `SLVERR` with zero data for reserved slots, and the selected AHB index for every probe.
5. **A monitor that fails fast is worth more than a long run.** One `$fatal` on the first mismatched handshake beats a 7M-cycle timeout.
6. **Negative tests prove the guard is wired.** A DMA gate that is never refused in a test may not be there.
7. **Write down the seams you have not tested.** AI done to PLIC is one of them here, and it is on the list.

## CTA
List your last five integration bugs. For each one, name the seam and the test that would have failed before the fix. If the test goes through a BFM sitting on the slave, it does not cross that seam.
