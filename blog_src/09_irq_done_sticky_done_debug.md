# IRQ, Done and Sticky Done, Debugging Completion Semantics: My Experiences From The Past: Sweat To Register To Reality

**Category:** CSR Design / Firmware Interface · **Level:** Intermediate · **Read time:** 8 min
**Related:** [08 MMIO vs forced signal injection](08-mmio-vs-forced-signal-injection.html) · [13 AI Engine start sequence](13-ai-engine-start-sequence.html) · [18 Status register truthiness](18-status-register-truthiness.html) · [26 Observability CSR design](26-observability-csr-design.html) · 123 xAI vision/AI IRQ to PLIC · Internal: 

## Hook
The waveform showed a one-cycle pulse on `irq_ai_done`. STATUS bit 1 stayed high until someone cleared it.
The register bit was sticky and the wire was not, and in our first SoC the wire did not even reach the interrupt controller.
If you wait on the wrong one of these, a test can hang, pass on stale data, or pass while checking nothing.

## At a Glance
- **Problem:** Completion was visible in three places (an FSM pulse, a sticky CSR bit and an IRQ wire), and tests and firmware mixed them up.
- **Root cause:** `irq_done` is a one-cycle pulse, and only when `CTRL.irq_en` is set. `done_sticky` latches on every finish and survives soft reset. Clearing it goes through the same CTRL write that also sets enable and irq_en.
- **Fix:** Poll STATUS bit 1 and treat the IRQ as informational. Clear stickies with `CTRL = 0x0303`, which keeps the engine enabled, after each run and after any soft reset.
- **Correction we found:** In the archived first-integration SoC, `irq_ai_done` ends at a local wire. It is not one of the PLIC sources, so polling was the only working completion path there.
- **Result:** Timeouts print `busy/done/ucode/ovf/irq_seen`, and stale completions from an earlier run cannot satisfy a later poll.

## Context
The AI Engine sits on AHB slot 6 at `0xA000_6000`. Its CSR block, `ai_engine_reg_map.v`, defines completion like this:

| Offset | Register | Bits that matter here |
|--------|----------|-----------------------|
| 0x00 | CTRL (write) | [0] enable, [1] irq_en, [2] start pulse, [3] soft_reset pulse, [8] clear done_sticky, [9] clear overflow_sticky. Applied only when WSTRB lane 0 is set |
| 0x00 | CTRL (read) | [9] overflow_sticky, [8] done_sticky, [1] irq_en, [0] enable |
| 0x10 | STATUS (read) | [0] busy, [1] done_sticky, [2] overflow_sticky, [3] ucode_loaded, [31:8] samples consumed |
| 0x14 / 0x18 | RESULT_LO / RESULT_HI | 64-bit accumulator result |

**Figure 1: Where the three completion signals live.**
```mermaid
flowchart LR
  UC["ai_engine_microcontroller<br/>finish_pulse"] -->|"status_done"| RM["ai_engine_reg_map<br/>done_sticky"]
  UC -->|"uctrl_finish_pulse"| IRQ["axi_ai_engine_top<br/>irq_done (1 cycle, needs irq_en)"]
  RM -->|"STATUS bit 1, CTRL bit 8"| CSR["AHB slot 6<br/>0xA000_6000"]
  CSR --> BR["AXI slot 15 bridge"]
  BR --> CPU["CPU or TB BFM poll"]
  IRQ --> TOP["xai_vision_ahb_top<br/>irq_ai_done"]
  TOP --> W["asic_top: xai_irq_ai_done<br/>local wire only"]
  W -.->|"not in irq_sources_i"| PLIC["PLIC<br/>uart_irq, gpio_irq, ext_interrupts"]
  W --> TBP["TB hierarchical probe<br/>tb_xai_irq_ai_done"]
```

## How It Works

### The sticky bit and its clear
```verilog
if (status_done) begin
    done_sticky <= 1'b1;
end
...
REG_CTRL: begin
  if (wr_strb[i] && (i == 0)) begin
    cfg_engine_enable <= wr_data[0];
    cfg_irq_enable    <= wr_data[1];
    if (wr_data[2]) pulse_start      <= 1'b1;
    if (wr_data[3]) pulse_soft_reset <= 1'b1;
    if (wr_data[8]) done_sticky      <= 1'b0;
    if (wr_data[9]) overflow_sticky  <= 1'b0;
  end
end
```

Three consequences follow straight from this code:

1. **A clear is also a configuration write.** Writing `0x100` to clear done also writes enable=0 and irq_en=0. The testcases write `0x0303` (enable, irq_en, clear done, clear overflow) so the engine stays configured.
2. **Clear beats set.** The clear is assigned after the set in the same `always` block, so if a finish and a clear land in the same cycle, the finish is lost. Clear before start, never while a run might be finishing.
3. **Soft reset does not clear the stickies.** `pulse_soft_reset` resets the FIFO, the hold buffer and the dispatch state in the top, but `done_sticky` is only cleared by CTRL bit 8 or by the hardware reset.

### The IRQ pulse
```verilog
irq_done <= 1'b0;
...
if (uctrl_finish_pulse && cfg_irq_enable) begin
    irq_done <= 1'b1;
end
```

With `irq_en` clear, there is no pulse at all. With it set, the pulse lasts one clock.

### The testbench poll
`xai_ai_wait_done` in `tb_helpers.sv` polls the sticky bit and samples the wire along the way:

```systemverilog
do begin
  if (tb_xai_irq_ai_done() === 1'b1)
    saw_irq = 1'b1;
  xai_ai_csr_read(TB_XAI_AI_REG_STATUS, st, resp);
  guard++;
  repeat (4) @(posedge clk);
end while (!st[1] && guard < max_cycles);
if (!st[1]) begin
  $display("[TB] AI STATUS on done timeout: busy=%0d done=%0d ucode=%0d ovf=%0d irq_seen=%0d", ...);
  $fatal(1, "[FAIL] AI run done timeout after %0d polls (irq_seen=%0d)", guard, saw_irq);
end
tb_check_behaviour("AI irq_done (optional pulse)", saw_irq || st[1]);
```

Be honest about what this checks. The wire is sampled once per loop iteration, and each iteration spends a full AXI read plus four clocks, so a one-cycle pulse usually falls between samples. The final check passes whenever `st[1]` is set, which is always true once the loop exits without a timeout. In other words, the IRQ check is informational and `irq_seen=0` in a passing log is normal. The sticky bit carries the verdict.

**Figure 2: done_sticky as a state machine.**
```mermaid
stateDiagram-v2
  state "Clear (STATUS bit1 = 0)" as CLR
  state "Set (STATUS bit1 = 1)" as SET
  [*] --> CLR: rst_n low
  CLR --> SET: finish pulse
  SET --> SET: soft reset (CTRL bit3)
  SET --> SET: further finish pulses
  SET --> CLR: CTRL write with bit8, WSTRB lane0
  CLR --> CLR: CTRL bit8 in same cycle as finish (clear wins)
```

## Failure / Debug Story
`tc_xai_ai_soft_reset.svh` is where the sticky semantics stopped being theory. The test runs the engine once from the CPU source with four words, polls STATUS bit 1, then applies a soft reset with `CTRL = 0x000B` (enable, irq_en, soft_reset). After 20 clocks it checks that busy is 0. Then it starts a second run.

The trap is the second poll. Soft reset clears the engine's datapath but not `done_sticky`, so STATUS bit 1 is still 1 from the first run. A second `do ... while (!rd_data[1])` loop would exit on its first read and report "Second run done" against the previous run's state. The test therefore writes `CTRL = 0x0303` after the reset to clear done and overflow while keeping enable and irq_en, and only then reconfigures `CFG0`, waits for `ucode_loaded`, pushes two new words and starts again. It finishes by checking that the second run reports no overflow.

The IRQ side of the story came from the RTL, not from a wave. The integration document draws `irq_ai_done` into the PLIC. In the archived `asic_top.v`, however, the xAI top's `irq_ai_done` is connected to a local `xai_irq_ai_done` wire, and the PLIC's `irq_sources_i` is `{uart_irq, gpio_irq, ext_interrupts[29:0]}`. Firmware on that SoC that waited for an AI interrupt would have waited forever. Polling the sticky bit was not just a preference there, it was the only path that worked.

**Figure 3: Run, soft reset, run, and where a stale done would fool the poll.**
```mermaid
sequenceDiagram
  participant TB as tc_xai_ai_soft_reset
  participant CTRL as CTRL 0x00
  participant ST as STATUS 0x10
  participant ENG as Engine
  TB->>CTRL: 0x0003 enable and irq_en
  TB->>ENG: 4 operand words via STREAM_DATA
  TB->>CTRL: 0x0007 start
  ENG-->>ST: finish sets done_sticky
  TB->>ST: poll until bit1 = 1
  TB->>CTRL: 0x000B soft reset
  Note over ST: done_sticky still 1
  TB->>CTRL: 0x0303 clear done and overflow, keep enable
  Note over ST: done_sticky now 0
  TB->>CTRL: 0x0003 then CFG0 0x0100_0201
  TB->>ENG: 2 operand words
  TB->>CTRL: 0x0007 start
  ENG-->>ST: finish sets done_sticky
  TB->>ST: poll bit1, then check bit2 = 0
```

## What Changed

| Aspect | Before | After |
|--------|--------|-------|
| Completion gate | IRQ edge or STATUS, chosen per test | STATUS bit 1 (sticky); IRQ sampled and logged only |
| Clearing stickies | `0x100` style writes possible | `0x0303`: clear done and overflow with enable and irq_en kept |
| When to clear | Not defined | After each run (cleanup in `tc_xai_ai_cpu_operand.svh`) and after any soft reset (`tc_xai_ai_soft_reset.svh`) |
| Timeout diagnostics | Generic timeout | `busy/done/ucode/ovf/irq_seen` printed before `$fatal` |
| IRQ to PLIC in archived SoC | Assumed from the integration diagram | Confirmed not wired; treat as an open integration item |

**Figure 4: Firmware-safe completion sequence.**
```mermaid
flowchart TD
  A["Read STATUS"] --> B{"done or overflow already set?"}
  B -->|"Yes"| C["Write CTRL 0x0303<br/>clear, keep enable and irq_en"]
  B -->|"No"| D["Configure CFG0, wait ucode_loaded"]
  C --> D
  D --> E["Push operands, write CTRL 0x0007 start"]
  E --> F{"IRQ wired and enabled?"}
  F -->|"Yes"| G["ISR runs, then reads STATUS to confirm bit1"]
  F -->|"No"| H["Poll STATUS bit1 with a guard"]
  G --> I["Read RESULT_LO and RESULT_HI"]
  H --> I
  I --> J["Check STATUS bit2 overflow"]
  J --> K["Write CTRL 0x0303 before the next run"]
```

## Repro / Checklist
Commands from the archived first-integration tree (`SoC64/Archive/Simple_RISCV_System/ASIC_RTL`):

```bash
make simulate-directed-only TESTCASE=TESTCASE_XAI_AI_SOFT_RESET XAI_VISION=1
make simulate-directed-only TESTCASE=TESTCASE_XAI_AI_CPU_OPERAND XAI_VISION=1
make xai-directed-regress
```

- Before each run, read STATUS. If done or overflow is already set, clear it with a write that also restores enable and irq_en.
- Never clear while a run might be finishing, because the clear wins.
- After a soft reset, assume the stickies are still set until you clear them.
- In waves, put `irq_done`, `done_sticky` and the poll's AXI reads on one view. Compare the pulse width with the poll period.
- Trace the IRQ from the IP port to the PLIC source vector in the top-level RTL. Do not trust the block diagram for this.
- Never use an IRQ alone as the completion gate. An ISR should still read STATUS.

## Lessons
1. Completion has three layers: the FSM pulse, the sticky CSR and the IRQ wire. Name each one in the register spec, together with its width and what clears it.
2. Put clear bits in a register of their own (or make them W1C with no side effects). When a clear shares a write with enable bits, every clear is also a reconfiguration.
3. Decide, and document, whether soft reset clears the stickies. Ours does not, and the test proves it.
4. Define the priority when set and clear happen in the same cycle. Here clear wins, which means "clear before start" is a rule, not a suggestion.
5. An IRQ check that can never fail is not a check. Either latch the pulse in the testbench with its own `always` block or label the check informational.
6. Verify interrupt wiring in the top-level RTL, not in a diagram.

## CTA
Draw one timing page: start pulse, busy, finish pulse, done_sticky set, IRQ pulse, clear write. Mark which signal each consumer should wait on. Hand it to every firmware and verification engineer on the project before the first ISR is written.
