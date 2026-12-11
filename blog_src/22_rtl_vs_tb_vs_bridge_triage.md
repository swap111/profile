# RTL vs Testbench vs Bridge: A Triage Framework: My Experiences From The Past: Sweat To Register To Reality

**Category:** Debug Methodology / SoC Integration · **Level:** Advanced · **Read time:** 10 min
**Related:** [02 AXI-AHB lane bug](02-axi-ahb-lane-bug-debug.html) · [03 False-pass testbench lessons](03-false-pass-testbench-lessons.html) · [14 Lessons from failed sim runs](14-lessons-from-failed-sim-runs.html) · [15 Mixed-width readback](15-robust-result-readback-mixed-width.html) · [18 Status register truthiness](18-status-register-truthiness.html) · 89 AXI64 to AHB32 CSR bridge

## Hook
CSR write returns OKAY. Readback on the CPU path is `0x00000000`. The same check in the directed test passes.
Three theories arrive in the first hour: the AI RTL is broken, the testcase is wrong, the bridge eats lanes. On this SoC the answer was "the bridge, and the slave too": the fix commit names both. A fixed order of questions is how you reach an answer like that without guessing.

## At a Glance
- **Problem:** integration bugs in a 64-bit AXI to 32-bit AHB SoC look the same whether they live in the peripheral RTL, the bridge, the testbench or the firmware.
- **Root cause:** each layer can produce "write OK, read wrong". A directed test and a CPU test stress different parts of the same path.
- **Fix:** a triage order: route first, then directed vs CPU, then lane and strobe evidence, then the slave, and only then the datapath.
- **Result:** three real cases on this SoC split cleanly into bridge plus slave strobe, slave protocol, and testbench monitor.

## Context
This is the archived SoC64-M SoC (`asic_top`, archived 23 Sep 2026). The directed TB and the CPU reach peripherals through the same core AXI port, interconnect and bridge. The difference is who drives the port and how:

- **Directed:** `axi_lite_master_write` forces `core_aw*` and `core_w*` with the exact register address. `xai_ai_csr_write` puts the data in the lane chosen by `addr[2]` and sets `wstrb` to `0x0F` or `0xF0`.
- **CPU:** the RISC-V core issues the store. The bridge's own comment states that the core "may emit bus-width-aligned awaddr for narrow stores (e.g. awaddr=0x...000 with wstrb=0xF0 for a 32-bit write at +4)".

**Figure 1: Same fabric, two drivers.**
```mermaid
flowchart LR
    FW["Firmware<br/>mmio32_write"] --> CORE["simple_riscv_core LSU<br/>aligned awaddr plus wstrb"]
    TB["Directed TB<br/>axi_lite_master_write"] -->|"force core_* with exact addr<br/>and lane-matched wstrb"| PORT["core AXI port"]
    CORE --> PORT
    PORT --> XB["axi_interconnect"]
    MON["TB AXI route monitor<br/>fatal on misroute"] -.-> XB
    XB --> BR["axi_to_ahb_bridge<br/>wr_upper from wstrb, rd_upper from addr bit 2"]
    BR --> AHB["ahb_interconnect_16"] --> SLV["ahb_lite_ai_ctrl"] --> RM["ai_engine_reg_map"]
```

## How It Works
The triage order, with the evidence each step needs:

| Step | Question | Evidence | Where |
|------|----------|----------|-------|
| 1 | Did the access reach the right slot? | `[AXI-ROUTE-AW/AR]` lines, fatal "route mismatch" | `+VERBOSE_AXI_MON`, `tb_asic_top.sv` monitor |
| 2 | Does directed pass where CPU fails? | Same register, both modes | `simulate-directed-only` vs CPU test |
| 3 | Do address and strobes differ between the two? | `awaddr`, `wstrb`, `ahb_haddr[2]`, `wr_upper`, `rd_upper` | `+VERBOSE_MMIO`, one VCD |
| 4 | Does the slave capture what the bus presents? | `reg_wr_en`, `reg_wr_strb`, `reg_wr_addr` | VCD of `ahb_lite_ai_ctrl` |
| 5 | Is the TB observing the right beat? | monitor sampling point (AW vs W), check helper used | `tb_asic_top.sv`, testcase |
| 6 | Only now: is the datapath wrong? | golden compare | `tb_check_u64_fatal` |

The route monitor (step 1) runs on every core transaction. It computes the expected AXI slot from the address and calls `$fatal` if the handshake landed on another slot or on more than one:

```systemverilog
if (exp_aw_slot >= 1 && exp_aw_slot <= 15 && aw_hs_slot != exp_aw_slot) begin
  $fatal(1, "[FAIL] AW route mismatch: addr=0x%016x exp_slot=%0d got_slot=%0d",
         i_dut.core_awaddr, exp_aw_slot, aw_hs_slot);
end
```

**Figure 2: The decision tree.**
```mermaid
flowchart TD
    S["Write OK, readback wrong"] --> R{"Route monitor clean?"}
    R -- no --> R1["Address map or interconnect decode"]
    R -- yes --> D{"Directed passes,<br/>CPU fails?"}
    D -- yes --> W{"awaddr or wstrb differ<br/>between the two?"}
    W -- yes --> W1["Bridge lane or strobe handling"]
    W -- no --> W2["Firmware: access width,<br/>pointer, compiler merge"]
    D -- "both fail" --> SL{"Slave captures correct<br/>addr, data, strobe?"}
    SL -- no --> SL1["Slave protocol: phase sampling,<br/>strobe timing"]
    SL -- yes --> DP["Register map or datapath RTL"]
    D -- "both pass,<br/>monitor says fail" --> TBM["TB observation:<br/>wrong beat or wrong helper"]
```

## Failure / Debug Story
**Case 1: Directed PASS, CPU FAIL (May 2026).** `INTEGRATION.md` recorded issue P1: the `xai_ai_engine_csr` CPU test read `0x00000000` for CTRL and CFG0 right after writing them, while the directed test passed and non-xAI CPU tests passed. In triage terms, step 2 points at the path and step 3 at the difference: the bridge ignored `wstrb`, so a CPU store with high strobes was sent as the wrong AHB word with the wrong data, and read data always came back in the low lane. Step 4 is where the second bug sat: in `ahb_lite_ai_ctrl.v`, `reg_wr_strb` was combinational from `hsize` and collapsed to byte-only when the bus went idle, so only byte 0 of each CSR was written. One commit (26 May 2026) fixed both. The verdict was "bridge **and** slave", not "bridge, not RTL".

**Case 2: Slave protocol (May 2026).** The `INTEGRATION.md` change log for 25 May lists a "pre-existing AHB protocol bug" in `ahb_lite_ai_ctrl.v`: the read path was made combinational and write-data sampling corrected. A bug in the slave's own AHB timing affects every master, so it does not show the directed-vs-CPU split. That absence is itself evidence for step 4.

**Case 3: Testbench observation (July 2026).** The commit "Fix AXI/AHB MMIO zero write-readback and GPIO TB false passes" changed the CPU-only monitor in `tb_asic_top.sv` to take GPIO/UART write data from the W beat with its strobe lanes, not from the AW handshake. Its comment explains why: "narrow SW @ +4 places bytes in upper lanes". The same commit hardened UART `wstrb` decode and the reserved-slot stubs in RTL. One symptom, two layers.

**Figure 3: Where Case 1 lost the value.**
```mermaid
sequenceDiagram
    participant FW as CPU store at +4
    participant BR as Bridge, before fix
    participant SL as ahb_lite_ai_ctrl, before fix
    participant RM as reg_map
    FW->>BR: awaddr aligned, wdata in upper lane, wstrb 0xF0
    BR->>SL: haddr word ignores wstrb, hwdata from lower lane
    SL->>SL: reg_wr_strb from live hsize, byte-only once bus idles
    SL->>RM: wrong word, or byte 0 only
    FW->>BR: read back
    BR-->>FW: hrdata always in lower lane
    FW->>FW: sees 0x00000000
```

## What Changed

| Before | After |
|--------|-------|
| Theories debated in parallel | Fixed step order: route, mode split, lane/strobe, slave, TB, datapath |
| "Directed passes, so the RTL is fine" | Directed passing proves the slot and the slave for exact, lane-matched accesses only |
| Bridge used low data lane, no `wstrb` | `wr_upper` from captured `wstrb`, `ahb_haddr[2] = wr_upper`, read data placed by `addr_q[2]` |
| Slave strobe combinational | Slave strobe registered with the write phase |
| TB monitor sampled data at AW | TB monitor samples W beats by strobe lane |

**Figure 4: Three cases, three layers.**
```mermaid
flowchart LR
    C1["Case 1<br/>CPU reads 0, directed passes"] --> L1["Bridge: wstrb and lane"]
    C1 --> L2["Slave: strobe timing"]
    C2["Case 2<br/>AHB read and write sampling"] --> L2b["Slave: AHB protocol"]
    C3["Case 3<br/>GPIO false passes"] --> L3["TB: monitor beat"]
    C3 --> L4["RTL: UART wstrb, stubs"]
```

## Repro / Checklist
From `ASIC_RTL/` of the archived tree:

```bash
# Step 1: route monitor on every core transaction
make simulate-directed-only TESTCASE=TESTCASE_AXI_AHB_SLOT_MATRIX SIM_PLUSARGS="+VERBOSE_AXI_MON"

# Step 2: same register, both modes
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_AI_ENGINE_CSR SIM_PLUSARGS="+VERBOSE_MMIO"
make xai-cpu-regress XAI_VISION_REGRESS_TESTS=xai_ai_engine_csr

# Step 3: one waveform with bridge and slave visible (drop +NO_VCD, deepen trace)
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_AI_ENGINE_CSR VERILATOR_TRACE_DEPTH=8
```

- Always run the same register check in directed and CPU mode before filing an IP bug.
- Capture `awaddr`, `wstrb`, `ahb_haddr[2]`, `hwdata`, `reg_wr_strb` and `axi_rdata` in one waveform.
- If directed and CPU differ only in address alignment or strobes, stop and look at the bridge.
- A fix in one layer does not clear the others. Case 1 needed two.
- Record the layer in the issue title and the commit message.

## Lessons
1. Triage is cheaper than parallel guessing. Agree on the order of questions before anyone opens RTL.
2. Directed vs CPU is the strongest discriminator on a mixed-width SoC, because the two drive the same port differently.
3. "Not the RTL" is a premature verdict. Our clearest bridge bug came with a slave bug attached.
4. Check the route before the data. A misrouted access makes every later step misleading.
5. The testbench is a layer too. If the monitor samples the wrong beat, a correct DUT looks wrong and a wrong DUT looks right.

## CTA
Write your SoC's triage order on one page: which question first, which evidence, which plusarg or waveform signal answers it. Use it on the next bug before anyone proposes a fix.
