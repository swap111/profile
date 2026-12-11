# AI Engine Bring-Up: Why Start Sequence Matters: My Experiences From The Past: Sweat To Register To Reality

**Category:** AI Accelerator Bring-Up / Firmware Sequencing · **Level:** Intermediate · **Read time:** 9 min
**Related:** [10 Ucode loaded vs real ucode](10-ucode-loaded-vs-real-ucode.html) · [09 IRQ done vs sticky done](09-irq-done-sticky-done-debug.html) · [06 Golden self-check for AI](06-golden-self-check-for-ai.html) · [08 MMIO vs forced signal injection](08-mmio-vs-forced-signal-injection.html) · [12 Register offset change management](12-register-offset-change-management.html) · [21 CSR smoke to E2E golden](21-csr-smoke-to-e2e-golden.html)

## Hook
Writing `CTRL = 0x7` in one shot looks efficient: enable, IRQ enable and start, all in one store.
On our behavioural AI engine, from a cold start, it does nothing at all. The start is refused because the engine is still "booting", and no error bit says so. You find out 50,000 polls later.

## At a Glance
- **Problem:** the engine's CTRL register mixes level bits (enable, irq_en) with one-clock pulses (start, soft_reset, clear-done, clear-overflow). Collapsing the sequence into fewer writes drops pulses or reads stale state.
- **Root cause:** start is ANDed with `ucode_loaded`, which needs enable plus about nine clocks. The run length is latched from CFG0 at start. Done is sticky until cleared.
- **Fix:** one canonical order, used by the directed tests and the IP integration tasks: `CTRL = 0x3`, wait for STATUS bit 3, `CFG0`, `CTRL = 0x7`, push operands, wait for done, read RESULT, `CTRL = 0x0303` to clear.
- **Result:** `tc_xai_nn_simple_cnn` and `tc_xai_ai_cpu_operand` use exactly this order and check RESULT against a golden model.

## Context
The xAI AI engine is AHB slot 6 at `0xA000_6000` in SoC64, reached from the RISC-V core through the AXI-to-AHB bridge. Operands enter a 16-deep FIFO through a three-way mux selected by `CFG0[25:24]`: vision (`0`), CPU (`1`) or internal crossbar feedback (`2`). In CPU mode, each 32-bit write to `STREAM_DATA` (`+0x38`) lands in a one-entry hold register, which feeds the FIFO.

**Figure 1: The control and data path a start sequence has to drive.**

```mermaid
flowchart LR
  CPU["RISC-V core"] --> BR["axi_to_ahb_bridge"]
  BR --> AHB["ahb_lite_ai_ctrl<br/>0xA000_6000"]
  AHB --> RM["ai_engine_reg_map<br/>CTRL, CFG0, STATUS"]
  AHB -- "STREAM_DATA +0x38" --> HOLD["MMIO hold register<br/>one entry"]
  HOLD -- "input_sel = 1" --> MUX["Operand mux"]
  VIS["Vision egress<br/>input_sel = 0"] --> MUX
  FB["Crossbar feedback<br/>input_sel = 2"] --> MUX
  MUX --> FIFO["Operand FIFO<br/>depth 16"]
  RM -- "enable, start pulse,<br/>vector_len" --> UC["Microcontroller"]
  UC -- "run_active" --> DISP["Dispatch to clusters"]
  FIFO --> DISP
  DISP -- "finish_pulse" --> RM
```

## How It Works
CTRL and CFG0, as decoded in `ai_engine_reg_map.v`:

| Field | Bits | Kind | Notes |
|-------|------|------|-------|
| CTRL.enable | `[0]` | level | Rewritten on every CTRL write |
| CTRL.irq_en | `[1]` | level | Rewritten on every CTRL write |
| CTRL.start | `[2]` | one-clock pulse | Accepted only if `ucode_loaded` and not already running |
| CTRL.soft_reset | `[3]` | one-clock pulse | Clears FIFO, hold register and run state; does not clear the sticky bits |
| CTRL.clr_done | `[8]` | one-clock pulse | Clears STATUS done |
| CTRL.clr_overflow | `[9]` | one-clock pulse | Clears STATUS overflow |
| CFG0.mode | `[7:0]` | level | |
| CFG0.vector_len | `[23:8]` | level | Latched into `words_target` at start; `0` is treated as `1` |
| CFG0.input_sel | `[25:24]` | level | `0` vision, `1` CPU, `2` feedback |
| STATUS | `[0]` busy, `[1]` done, `[2]` overflow, `[3]` ucode_loaded | read | Done and overflow are sticky |

The canonical sequence, from `tc_xai_nn_simple_cnn.svh` in the CVA6-based tree:

```systemverilog
// Enable -> ucode -> start -> stream operands (matches IP tc_simple_cnn_golden flow).
xai_ai_csr_write(TB_XAI_AI_REG_CTRL, 32'h0000_0003);   // enable + irq_en
xai_ai_wait_ucode_loaded();                            // STATUS[3]
xai_ai_csr_write(TB_XAI_AI_REG_CFG0, 32'h0100_0401);   // input_sel=1 (CPU), vector_len=4, mode=1
xai_ai_csr_write(TB_XAI_AI_REG_CTRL, 32'h0000_0007);   // + start
repeat (10) @(posedge clk);
tb_xai_push_cpu_operand(32'h0403_0201);                // STREAM_DATA, x4
...
xai_ai_wait_done();                                    // STATUS[1]
xai_ai_read_result64(observed);
tb_check_u64_fatal("AI RESULT golden", $unsigned(observed), $unsigned(expected));
...
xai_ai_csr_write(TB_XAI_AI_REG_CTRL, 32'h0000_0303);   // clear done + overflow, keep enable + irq_en
```

The IP-level integration tasks in `tb_integrated_tasks.vh` follow the same shape. `configure_ai_engine` writes `0x3` and then CFG0, `wait_ai_ucode` polls bit 3, `start_ai_and_wait_irq` writes `0x7`, and `clear_ai_status` writes `0x0303`.

**Figure 2: The canonical start sequence, end to end.**

```mermaid
sequenceDiagram
  participant SW as TB or firmware
  participant RM as reg_map
  participant UC as microcontroller
  participant Q as hold reg and FIFO
  SW->>RM: CTRL = 0x3 (enable, irq_en)
  RM->>UC: engine_enable = 1, boot counter runs
  loop until STATUS bit 3
    SW->>RM: read STATUS
  end
  SW->>RM: CFG0 = 0x0100_0401
  SW->>RM: CTRL = 0x7 (start pulse)
  RM->>UC: start accepted, words_target = 4
  loop 4 operands
    SW->>Q: STREAM_DATA write, then wait 16 clocks
    Q->>UC: dispatch while run_active
  end
  UC->>RM: finish_pulse, done sticky = 1
  SW->>RM: poll STATUS bit 1, read RESULT_LO and RESULT_HI
  SW->>RM: CTRL = 0x0303 (clear stickies, keep enable)
```

## Failure / Debug Story
Each rule in the sequence exists because the RTL punishes breaking it in a specific, quiet way. I traced each one to the code. For a bring-up engineer, the failure signature is what matters:

| Shortcut | What the RTL does | What you see |
|----------|-------------------|--------------|
| `CTRL = 0x7` from cold | Enable and start register on the same clock. Start is ANDed with `ucode_loaded = 0` and dropped | Done timeout. Dump shows `busy=0 done=0 ucode=1` |
| Skip clr_done before a re-run | Done stays sticky from the last run | `wait_done` returns at once. RESULT is the previous or a partial run |
| Program CFG0 after start | `words_target` was latched from the old `vector_len` at start | Run ends after the wrong number of words |
| Push more words than `vector_len` | Extras stay in the FIFO; only soft reset or reset empties it | The next run consumes stale operands first, and its golden check fails |
| Write STREAM_DATA again before the hold register drains | A write that finds the hold register full is dropped, with no flag | Fewer samples than expected, and a done timeout |
| Clear stickies with `CTRL = 0x100` | Every CTRL write rewrites enable and irq_en from bits 0 and 1 | The clear also disables the engine, and `ucode_loaded` drops |
| Rely on the done IRQ in the SoC | IRQ pulses for one clock, and only if `irq_en` is set. In the archived SoC top it is not routed to the PLIC | Poll STATUS bit 1; the "AI DONE ISR" is still an open item |

The earlier version of this article blamed a one-shot `0x7` for "overflow sticky with RESULT garbage". The RTL says otherwise. Overflow comes from the operand FIFO refusing a valid word: the selected source is valid while the engine is disabled or the FIFO is full. A refused start sets nothing. The "RESULT from a previous test" symptom is real, but its cause is a done bit that was never cleared, not a start issued too early.

The rule people most often get wrong is the one that looks optional: `CTRL = 0x0303`, not `0x0300`. The clear bits are pulses, but enable and irq_en are levels, and every CTRL write rewrites them.

**Figure 3: Diagnosing a stuck or wrong AI run from STATUS.**

```mermaid
flowchart TD
  A["Run did not finish or RESULT is wrong"] --> B{"STATUS bit 3 ucode_loaded?"}
  B -- "0" --> C["Enable never set, or a later CTRL write cleared it<br/>check for 0x100 or 0x300 writes"]
  B -- "1" --> D{"busy bit 0?"}
  D -- "0, done 0" --> E["Start was refused<br/>start written before bit 3 rose"]
  D -- "1" --> F{"SAMPLES below vector_len?"}
  F -- "yes" --> G["Operands missing<br/>input_sel not 1, or STREAM_DATA writes dropped"]
  F -- "no" --> H["Check dispatch and cluster path"]
  D -- "0, done 1" --> I{"Done cleared before this run?"}
  I -- "no" --> J["Stale done, RESULT from an earlier run"]
  I -- "yes" --> K{"Extra words left from the last run?"}
  K -- "yes" --> L["Stale FIFO operands, soft reset between runs"]
  K -- "no" --> M["Compare against golden, check overflow bit 2"]
```

## What Changed

| Item | Before | After |
|------|--------|-------|
| Enable and start | Combined in one CTRL write by some helpers | Separate writes, with a bit-3 poll in between |
| Firmware helper `ai_start_and_wait()` | Writes enable, irq_en and start together | Only called after `ai_wait_ucode()` (it is safe then, because enable is already set) |
| CFG0 | Sometimes written after start | Always written before the start write |
| Clearing stickies | Ad hoc | `0x0303`, which keeps enable and irq_en |
| Operand count | Implicit | Number of pushes matches `vector_len`; SAMPLES checked against it |
| Completion | IRQ assumed | Poll STATUS bit 1; IRQ to PLIC tracked in `OPEN_TASKS.md` |

**Figure 4: The start sequence as an FSM the firmware must walk.**

```mermaid
stateDiagram-v2
  state "Off" as OFF
  state "Enabled<br/>CTRL = 0x3" as EN
  state "Ready<br/>STATUS bit 3 = 1" as RDY
  state "Configured<br/>CFG0 written" as CFG
  state "Running<br/>CTRL = 0x7" as RUN
  state "Done<br/>STATUS bit 1 = 1" as DONE
  [*] --> OFF
  OFF --> EN: write 0x3
  EN --> RDY: poll bit 3
  RDY --> CFG: write CFG0
  CFG --> RUN: write 0x7
  RUN --> RUN: push vector_len operands
  RUN --> DONE: finish
  DONE --> RDY: read RESULT, write 0x0303
  EN --> EN: start written early is dropped
```

## Repro / Checklist
From `SoC64/Advanced_RISCV_System/soc`:

```bash
# Canonical run with golden check (CPU operands through STREAM_DATA)
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN

# Same order with a different operand set
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_AI_CPU_OPERAND

# Soft reset mid-flow, then recovery
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_AI_SOFT_RESET
```

- [ ] `0x3`, poll bit 3, CFG0, `0x7`, in that order. No start bit in the first CTRL write.
- [ ] The number of `STREAM_DATA` writes equals `CFG0.vector_len`, with the hold register drained between writes (the TB waits 16 clocks).
- [ ] Clear with `0x0303` before every re-run. Never write CTRL with bit 0 low unless you mean to disable.
- [ ] On a timeout, read the dump line: `busy`, `done`, `ucode`, `ovf`, `irq_seen`.
- [ ] Check the CTRL write order in the testcase source, or on the waveform at the AHB slave. `+VERBOSE_MMIO` logs core-master MMIO helpers, but not `axi_lite_master_write`.
- [ ] Soft reset between runs if a previous run may have left operands in the FIFO.

## Lessons
1. **An accelerator's CTRL register is a protocol, not a variable.** Level bits and pulse bits share one word, and every write rewrites the levels.
2. **Refused commands should be loud.** A start dropped during boot and a stream write dropped by a full hold register both look like silence. A sticky "rejected" bit would turn timeouts into one-line diagnoses.
3. **Latch points define order.** `vector_len` is captured at start, so CFG0 must come first. Find the latch point for every config field.
4. **Sticky bits need an explicit owner.** Whoever starts a run clears done first, with a value that keeps enable set.
5. **Learn the failure signatures.** `busy=0 done=0 ucode=1` means the start was refused. `done=1` at once means a stale done bit. Fewer samples than expected means operands were dropped.
6. **Do not assume an IRQ is wired just because the IP has one.** In the archived SoC it ends at a local wire. Polling is the contract until the ISR item closes.

## CTA
Write your accelerator's start sequence as a numbered recipe next to the register map. For each step, add the RTL line that makes it necessary and the symptom you see if it is skipped. Reject any helper that collapses enable and start into one write.
