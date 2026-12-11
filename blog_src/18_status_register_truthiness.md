# Status Register Truthiness: When CSR Bits Lie by Omission: My Experiences From The Past: Sweat To Register To Reality

**Category:** CSR Design / Firmware-Hardware Contract · **Level:** Intermediate · **Read time:** 9 min
**Related:** [09 IRQ done vs sticky done](09-irq-done-sticky-done-debug.html) · [10 ucode_loaded vs real ucode](10-ucode-loaded-vs-real-ucode.html) · [13 AI engine start sequence](13-ai-engine-start-sequence.html) · [15 Mixed-width readback](15-robust-result-readback-mixed-width.html) · [26 Observability CSR design](26-observability-csr-design.html)

## Hook
`STATUS[3]` on our AI engine is called `ucode_loaded`. It goes high nine clocks after you enable the engine, whether or not any microcode exists.
That bit is not lying. It is doing exactly what the RTL says. The lie is in the name, and in every test that treats it as proof of something it never checked.

## At a Glance
- **Problem:** a status bit that reads 1 can mean "live", "happened at least once", or "a placeholder counter finished". Firmware and tests treated all three the same.
- **Root cause:** the register map mixes live bits, sticky bits and a stub bit in one word, and the documentation lists names without their semantics.
- **Fix:** read STATUS through one lane-aware helper, classify every bit (live, sticky, stub), clear stickies before you trust them, and treat the IRQ as a hint, not the completion signal.
- **Result:** completion is decided by `STATUS.done` (sticky), the IRQ is recorded but optional, and `ucode_loaded` is listed as a deferred placeholder in `OPEN_TASKS.md`.

## Context
The xAI behavioural AI engine sits at `0xA000_6000` (AHB slot 6) in the archived SoC64-M SoC. Its STATUS register is at `+0x10`. The engine's microcontroller, register map and IRQ logic are all in `SoC64/IP/xAI_VISION_Behavioural/AXI_AI_Engine/rtl/`.

**Figure 1: Where each STATUS bit comes from.**
```mermaid
flowchart LR
    MC["ai_engine_microcontroller<br/>boot_counter, run_active"] -->|"ucode_loaded"| RM["ai_engine_reg_map<br/>STATUS @ 0x10"]
    TOP["axi_ai_engine_top<br/>global_busy"] -->|"busy"| RM
    MC -->|"finish_pulse"| DS["done_sticky"]
    FIFO["operand FIFO<br/>status_operand_overflow"] --> OS["overflow_sticky"]
    DS --> RM
    OS --> RM
    CNT["samples_consumed"] -->|"bits 31..8"| RM
    MC -->|"finish_pulse and irq_enable"| IRQ["irq_done<br/>one-cycle pulse"]
    RM --> BUS["AHB slave, bridge, AXI<br/>to TB or firmware"]
```

## How It Works
The read path in `ai_engine_reg_map.v`:

```verilog
REG_STATUS: rd_data = {status_samples_consumed[23:0], 4'd0,
                       status_ucode_loaded, overflow_sticky, done_sticky, status_busy};
REG_CTRL:   rd_data = {22'd0, overflow_sticky, done_sticky, 4'd0,
                       cfg_irq_enable, cfg_engine_enable};
```

The truth table we now keep next to the register map:

| Bit | Name | Kind | Set by | Cleared by | Firmware may rely on it for |
|-----|------|------|--------|------------|-----------------------------|
| STATUS[0] | busy | live | engine activity | engine idle | "still running" right now |
| STATUS[1] | done | sticky | microcontroller finish pulse | CTRL[8]=1 | run completion |
| STATUS[2] | overflow | sticky | selected operand source valid while FIFO not ready | CTRL[9]=1 | "an operand was lost" |
| STATUS[3] | ucode_loaded | stub | `boot_counter` reaches 8 after enable | soft reset or enable=0 | nothing beyond "enabled and counted" |
| STATUS[31:8] | samples | live counter | operands consumed (low 24 bits) | new run / reset | progress estimate |
| irq_done | (wire) | 1-cycle pulse | finish pulse with CTRL[1]=1 | next cycle | a hint to go and read STATUS |

Two details in the RTL change how firmware should behave:

- In `ai_engine_microcontroller.v`, a start is accepted only when `start_cmd && !run_active && ucode_loaded`. A start written before `ucode_loaded` is high is dropped, and nothing records that it was dropped.
- The CTRL write decode in `ai_engine_reg_map.v` acts only when byte lane 0 is strobed. The clear bits (8, 9) live in byte 1, so a write that strobes only byte 1 clears nothing.

**Figure 2: The engine state as firmware sees it.**
```mermaid
stateDiagram-v2
    state "Disabled" as DIS
    state "Counting to ucode_loaded" as BOOT
    state "Ready, loaded=1" as RDY
    state "Running, busy=1" as RUN
    state "Done sticky=1" as DONE
    [*] --> DIS
    DIS --> BOOT: CTRL enable=1
    BOOT --> RDY: boot_counter reaches 8
    BOOT --> BOOT: start written here is dropped
    RDY --> RUN: CTRL start=1
    RUN --> DONE: finish pulse, IRQ pulse if enabled
    DONE --> RDY: CTRL clear done
    RDY --> DIS: enable=0 or soft reset
    DONE --> DIS: enable=0 or soft reset
```

## Failure / Debug Story
**The bus path, not the bit.** In May 2026 the CPU firmware test `test_xai_ai_engine_csr.c` read back `0x00000000` for CTRL and CFG0 right after writing them, while the directed test passed (`INTEGRATION.md`, issue P1). The status bits were not wrong; the AXI-to-AHB bridge ignored `wstrb`, and the AI slave's write strobe collapsed to byte 0 on an idle bus. The fix landed in the bridge and in `ahb_lite_ai_ctrl.v` (article 15). First question on any odd status value: did this word come through the path I think it did?

**The lane that happens to work.** Several testcases read STATUS with a raw slice, for example `rd_data[3]` and `rd_data[1]`. That is correct only because `+0x10` has `addr[2]=0`, so STATUS arrives in the low lane. The same pattern on SAMPLES (`+0x1C`, `addr[2]=1`) reads the empty lane: `tc_xai_vision_ai_e2e.svh` prints `rd_data[31:0]` for SAMPLES, which by the bridge code is the zero lane. The helper `xai_ai_csr_read` extracts the lane by address and avoids this.

**The pulse you poll for.** `irq_done` is high for one clock. `xai_ai_wait_done` samples it between STATUS reads that each take several clocks, so it can miss it. That is why the helper decides completion on `STATUS[1]` and logs the IRQ only as `AI irq_done (optional pulse)`. Firmware that waits only for the IRQ has the opposite problem: if the ISR is late or the line is not wired, it waits forever. In this SoC the line is not yet routed to the PLIC.

**The stub that passes.** `tc_xai_ai_engine_csr.svh` and `test_xai_ai_engine_csr.c` both check `ucode_loaded == 1`. Both pass on an engine with no microcode, because the bit is a counter. `OPEN_TASKS.md` records the real work as deferred: a versioned microcode format, a load/validate flow and observability CSRs (`ucode_version`, `ucode_crc_ok`, `ucode_pc`, `last_opcode`, `err_code`).

**Figure 3: Three questions before you believe a bit.**
```mermaid
flowchart TD
    A["Bit reads 1"] --> Q1{"Right register?<br/>offset and response OKAY"}
    Q1 -- no --> F1["Address or bridge problem"]
    Q1 -- yes --> Q2{"Right lane?<br/>extracted by addr bit 2"}
    Q2 -- no --> F2["Lane problem: raw slice on an odd word"]
    Q2 -- yes --> Q3{"Right meaning?<br/>live, sticky or stub"}
    Q3 -- stub --> F3["Proves enable and a counter only"]
    Q3 -- sticky --> F4["Happened since last clear:<br/>did you clear it before the run?"]
    Q3 -- live --> F5["True at the sample instant only"]
```

## What Changed

| Before | After |
|--------|-------|
| Raw `rd_data[n]` slices in testcases | `xai_ai_csr_read(TB_XAI_AI_REG_STATUS, st, resp)` with lane extraction |
| Completion = IRQ seen | Completion = `STATUS.done`; IRQ recorded as optional |
| `ucode_loaded` treated as "microcode OK" | Classified as a stub; real load/validate deferred in `OPEN_TASKS.md` |
| Sticky bits read without a prior clear | Clear with `CTRL = 0x0303` (enable, irq_en, clear done, clear overflow) after a run |
| Unbounded wait on a pulse | Bounded poll (default 50,000 polls) that prints `busy`, `done`, `ucode`, `ovf`, `irq_seen` before `$fatal` |

**Figure 4: Polling contract.**
```mermaid
sequenceDiagram
    participant FW as Firmware or TB
    participant AI as AI engine CSRs
    FW->>AI: CTRL = enable plus irq_en
    loop until STATUS bit 3
        FW->>AI: read STATUS
    end
    FW->>AI: CFG0, then CTRL start
    loop until STATUS bit 1 or timeout
        FW->>AI: read STATUS, note IRQ if seen
    end
    FW->>AI: read RESULT_LO, RESULT_HI, SAMPLES
    FW->>AI: CTRL clear done and clear overflow
```

## Repro / Checklist
From `ASIC_RTL/` of the archived tree (pass `XAI_PKG_ROOT`/`MIPI_CSI2_ROOT` explicitly after the archive move):

```bash
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_AI_ENGINE_CSR SIM_PLUSARGS="+NO_VCD"
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN SIM_PLUSARGS="+NO_VCD +VERBOSE_MMIO"
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_AI_SOFT_RESET SIM_PLUSARGS="+NO_VCD"
```

- Write the truth table: bit, live/sticky/stub, set by, cleared by, safe to rely on for.
- Read status through a helper that extracts the lane by address. Raw slices only work on even words.
- Clear stickies before the run whose outcome you want to read.
- Decide completion on a sticky bit; use the IRQ to wake up, not to decide.
- Never write START before the "ready" bit is high, and add a sticky "start dropped" bit if your hardware can drop it.
- Mark stub bits as stubs in the register documentation, not only in a task list.

## Lessons
1. "Bit set" is three questions: right register, right lane, right meaning.
2. Live, sticky and pulse are different contracts. Put the kind in the register table.
3. A placeholder bit with a real-sounding name will be trusted. Name it for what it does, or document it next to the register.
4. Silent drops (a start before ready, a write without lane-0 strobe) are status the hardware has but does not show.
5. When the CPU and directed paths disagree on a status value, suspect the path before the bit.

## CTA
Take your accelerator's STATUS register and add one column to its documentation: live, sticky, pulse or stub. Then grep your firmware for every place that relies on a stub bit.
