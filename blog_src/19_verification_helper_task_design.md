# Verification Helper Task Design: Building a TB Standard Library: My Experiences From The Past: Sweat To Register To Reality

**Category:** Testbench Architecture / SystemVerilog · **Level:** Intermediate · **Read time:** 9 min
**Related:** [04 Lane-aware MMIO helpers](04-lane-aware-mmio-helpers.html) · [07 Directed-only verification mode](07-directed-only-verification-mode.html) · [08 MMIO vs forced injection](08-mmio-vs-forced-signal-injection.html) · [15 Mixed-width readback](15-robust-result-readback-mixed-width.html) · [17 Regression summary](17-regression-summary-signal-to-noise.html) · 55 TB helpers DMA/LPDDR5 API

## Hook
In our 13 xAI directed testcases there are 56 calls to non-fatal checks and 5 calls to fatal ones. In the other 18 directed testcases the ratio is the other way round: 17 non-fatal, 63 that stop the simulation.
Same helper library, same team, two different habits. Only one of them can fail a regression.

## At a Glance
- **Problem:** a shared helper library (`tb_helpers.sv`) gave testcase authors both "log and continue" and "log and stop" checks. Directed runs report PASS whenever the testcase returns without `$fatal`.
- **Root cause:** non-fatal checks print `FAIL` in a `[TB][CHECK]` line but do not change the verdict. In the archived tree, `+QUIET_CHECKS` also hid those FAIL lines.
- **Fix:** fatal checks at every stimulus/response boundary, non-fatal only for optional behaviour, and (in the current tree) `+QUIET_CHECKS` hides PASS lines only.
- **Result:** testcases read like scripts, bus mechanics live in one file, and a mismatch either stops the run or is explicitly labelled optional.

## Context
`ASIC_Simulation/tb/tb_helpers.sv` (969 lines) is the standard library for the archived SoC64-M SoC testbench (`tb_asic_top`, archived 23 Sep 2026). Its header states the rule: all directed access goes through `axi_lite_master_*` on the core's AXI port, so stimulus crosses the same interconnect and slaves as CPU traffic. The peripheral wrappers add a base address; they never force a slave's ports.

**Figure 1: Where the helpers sit.**
```mermaid
flowchart LR
    TC["tc_*.svh testcase<br/>script-like"] --> L4["Flows and golden<br/>xai_ai_*, lpddr5_behav_init, dma_*"]
    TC --> L3["Peripheral wrappers<br/>gpio_, uart_, clint_, plic_, sram_"]
    L4 --> L2["Bus primitives<br/>axi_lite_master_write / read"]
    L3 --> L2
    L2 -->|"force core_aw*, core_w*, core_ar*"| CORE["i_dut core AXI port"]
    CORE --> XB["axi_interconnect"] --> SL["Slaves and AXI-to-AHB bridge"]
    TC --> L1["Checks and reporting<br/>tb_check_*, tb_report_test_*"]
    L4 --> L1
    L3 --> L1
```

## How It Works
The library has five groups. Names are as they appear in the file.

| Group | Helpers | Behaviour on mismatch |
|-------|---------|----------------------|
| Log switches | `tb_check_log_enabled()` (off with `+QUIET_CHECKS`), `tb_mmio_log_enabled()` (on with `+VERBOSE_MMIO`) | n/a |
| Lane extraction | `tb_axi_rdata_word32(addr, rdata)`, `tb_axi_rdata_csr32(rdata)`, `tb_axi_rdata_byte(rdata, addr_lo)` | n/a |
| Checks | `tb_check_u32/u64/behaviour` | print only |
| | `tb_check_u8/u32/u64_fatal`, `tb_check_axi_ok`, `tb_check_axi_slverr`, `*_read_expect` | print, then `$fatal` with `[FAIL]` |
| Bus primitives | `axi_lite_master_write(addr, data, strb, resp)`, `axi_lite_master_read(addr, data, resp)` | `$fatal` after 500 cycles without B or R |
| Flows | `xai_ai_csr_read/write`, `xai_ai_stream_write`, `xai_ai_wait_ucode_loaded(300)`, `xai_ai_wait_done(50000)`, `xai_ai_read_result64`, `lpddr5_behav_init`, `dma_start_transfer`, `dma_poll_status` | fatal on bad response or timeout |
| Golden | `tb_xai_model_cycle_sum`, `tb_xai_golden_accum_4words` | returns expected value |
| Reporting | `tb_report_test_pass/fail`, `tb_fatal_test_fail` | writes `[TB][RESULT]` |

A good testcase uses only the top rows. This is the real `tc_ahb_uart_gpio_slots.svh` loop:

```systemverilog
for (int i = 0; i < 5; i++) begin
  axi_lite_master_write(uart_base + 64'h0, {56'h0, uart_pat[i]}, 8'hFF, resp);
  tb_check_axi_ok($sformatf("AHB UART write probe %0d", i), resp);
  axi_lite_master_read(uart_base + 64'h0, rd_data, resp);
  tb_check_axi_ok($sformatf("AHB UART read probe %0d", i), resp);
  tb_check_u8_fatal($sformatf("AHB UART loopback probe %0d", i),
                    tb_axi_rdata_byte(rd_data, 3'h0), uart_pat[i]);
end
```

The bus primitive holds the forces for the whole handshake and re-applies address and data every cycle until `core_bvalid`, then releases them. The CSR helper builds the lane for the 64-bit beat from the address:

```systemverilog
if (reg_addr[2]) begin wdata = {csr_val, 32'h0}; strb = 8'hF0; end
else             begin wdata = {32'h0, csr_val}; strb = 8'h0F; end
axi_lite_master_write(reg_addr, wdata, strb, resp);
tb_check_axi_ok("xAI AI CSR write", resp);
```

**Figure 2: One helper write through the core port.**
```mermaid
sequenceDiagram
    participant TC as Testcase
    participant H as xai_ai_csr_write
    participant P as axi_lite_master_write
    participant D as i_dut core port
    TC->>H: reg_addr, csr_val
    H->>H: pick lane from addr bit 2, set wstrb 0x0F or 0xF0
    H->>P: addr, wdata, strb
    P->>D: force awaddr, wdata, wstrb, then awvalid and wvalid
    loop until core_bvalid, max 500 cycles
        P->>D: re-force address and data
    end
    D-->>P: bresp
    P->>D: drop valids, wait 2 clocks, release forces
    P-->>H: resp
    H->>H: tb_check_axi_ok, fatal unless OKAY
```

## Failure / Debug Story
**Non-fatal checks do not fail a directed run.** `tb_asic_top.sv` calls `tb_report_test_pass("directed")` after the selected testcase returns. A `tb_check_u32` mismatch prints `[TB][CHECK] ... FAIL` and the run still ends with `[TB][RESULT] TEST PASS: directed`. The summary parser looks for the RESULT line first, so the regression shows PASS.

The CSR smoke test is the clearest case. `tc_xai_ai_engine_csr.svh` checks CTRL, CFG0 mode, vector length, input select, TARGET, `ucode_loaded` and busy-after-reset, all with non-fatal `tb_check_u32`. Its CPU mirror, `test_xai_ai_engine_csr.c`, calls `test_fail()` on the first mismatch. The firmware version is stricter than the directed version of the same test.

**Quiet mode hid failures.** In the archived tree, the non-fatal check functions start with `if (!tb_check_log_enabled()) return;`. Run with `+QUIET_CHECKS` and a non-fatal mismatch prints nothing at all. The current tree changed both the code and the help text: `if (pass && !tb_check_log_enabled()) return;` and "Suppress PASS [TB][CHECK] lines (FAIL always shown)".

**Figure 3: What each check style does to the verdict.**
```mermaid
flowchart TD
    M["Mismatch detected"] --> K{"Which helper?"}
    K -- "tb_check_u32 (non-fatal)" --> Q{"+QUIET_CHECKS?"}
    Q -- "no" --> P1["CHECK line says FAIL"]
    Q -- "yes, archived tree" --> P2["Nothing printed"]
    P1 --> R1["Testcase returns:<br/>RESULT TEST PASS"]
    P2 --> R1
    K -- "tb_check_u32_fatal" --> F1["CHECK line, then fatal with FAIL tag"]
    F1 --> R2["Simulator exits non-zero:<br/>RESULT TEST FAIL"]
```

**Figure 4: Fatal vs non-fatal check calls in the directed testcases (archived tree).**
```mermaid
pie showData
    title Direct check calls in 13 tc_xai testcases
    "Non-fatal (tb_check_u32, u64, behaviour)" : 56
    "Fatal (_fatal, axi_ok, axi_slverr)" : 5
```

For comparison, the 18 non-xAI directed testcases contain 17 non-fatal calls and 63 that stop the run (including `*_read_expect`). The counts are direct calls in the testcase files; helper-internal checks, such as the OKAY check inside `xai_ai_csr_read`, are not included.

## What Changed

| Rule | Archived tree | Target (and current tree where noted) |
|------|---------------|---------------------------------------|
| Where bus mechanics live | only in `axi_lite_master_*`; `grep "force " tc_*.svh` finds nothing | keep it that way |
| Data checks at a boundary | fatal in most non-xAI tests, non-fatal in most xAI tests | `tb_check_u32_fatal` / `*_read_expect` everywhere |
| Optional behaviour | `tb_check_behaviour("AI irq_done (optional pulse)", ...)` in `xai_ai_wait_done` | "optional" in the check name, nowhere else non-fatal |
| `+QUIET_CHECKS` | hid PASS and FAIL lines of non-fatal checks | hides PASS lines only (current tree) |
| Wait tasks | bounded (`max_cycles` default), print state before `$fatal` | same |
| Golden | `tb_xai_golden_accum_4words` mirrors the round-robin core dispatch (0, 2, 1, 3) | same, compared with a fatal check |

## Repro / Checklist
From `ASIC_RTL/` of the archived tree:

```bash
# A testcase built only from helpers, fatal checks throughout
make simulate-directed-only TESTCASE=TESTCASE_AHB_UART_GPIO_SLOTS SIM_PLUSARGS="+NO_VCD"

# Same run with quiet checks: count the CHECK lines that remain
make simulate-directed-only TESTCASE=TESTCASE_AHB_UART_GPIO_SLOTS SIM_PLUSARGS="+NO_VCD +QUIET_CHECKS"

# Audit fatal vs non-fatal calls per testcase
grep -cE "tb_check_(u32|u64|behaviour)\(" ../ASIC_Simulation/testcases/tc_*.svh
grep -cE "_fatal\(|tb_check_axi_(ok|slverr)\(|_read_expect\(" ../ASIC_Simulation/testcases/tc_*.svh
```

- New testcase: include the helpers; no local bus tasks, no raw `force` on `core_*`.
- New peripheral: write its flow helpers before its first testcase.
- Any value read back after stimulus: fatal check.
- Any optional observation: `tb_check_behaviour` with "optional" in the name.
- Every wait task: a `max_cycles` default and a state dump before `$fatal`.
- Prove the quiet mode: inject one mismatch, run with `+QUIET_CHECKS`, and make sure it is still visible.

## Lessons
1. A helper library is a coding standard. Its defaults decide what "a test" means.
2. If the verdict is "returned without `$fatal`", every non-fatal check is a comment, not a test.
3. Noise controls must never hide failures. Test the quiet mode the same way you test the checks.
4. Put lane and strobe rules in one helper. Testcases should not know which half of the beat a register uses.
5. Audit habits by counting. A ratio of 56 to 5 tells you more than a code review of one file.

## CTA
Run two greps on your testcase directory: one for non-fatal checks, one for fatal checks. If any test has only non-fatal ones, it can never fail. Fix that test first.
