# Ucode Loaded vs Real Ucode: The Gap Between Ready and Correct: My Experiences From The Past: Sweat To Register To Reality

**Category:** AI Accelerator Bring-Up / Behavioural Models · **Level:** Intermediate · **Read time:** 8 min
**Related:** [13 AI engine start sequence](13-ai-engine-start-sequence.html) · [09 IRQ done vs sticky done](09-irq-done-sticky-done-debug.html) · [06 Golden self-check for AI](06-golden-self-check-for-ai.html) · [18 Status register truthiness](18-status-register-truthiness.html) · [25 Deferred work and OPEN_TASKS](25-deferred-work-open-tasks-discipline.html) · 100 ResNet systolic 120 TOPS upgrade

## Hook
STATUS bit 3 is called `ucode_loaded`. In our behavioural AI engine it goes high when a 4-bit counter reaches 8 after enable. No microcode is read and nothing is checked.
Every testbench task and every CPU test waits for that bit before it starts the engine. That is the right habit. But the bit only means "the boot timer expired", not "your program is in place".

## At a Glance
- **Problem:** a STATUS bit whose name promises more than the RTL delivers. In the behavioural model, `ucode_loaded` is a timer, and a start command issued before it rises is silently dropped.
- **Root cause:** `ai_engine_microcontroller.v` sets `ucode_loaded` from `boot_counter == 8`. There is no fetch, no program counter and no CRC. The bit clears again on soft reset or when enable drops.
- **What we do:** gate `start` on bit 3 in every flow (TB task `xai_ai_wait_ucode_loaded`, firmware `ai_wait_ucode`). Keep "real microcode" as a named deferred item in `OPEN_TASKS.md`, with the observability CSRs it will need.
- **Result:** the start protocol firmware learns today will still be right when real microcode arrives. The one thing that changes is how long the wait lasts and what can make it fail.

## Context
SoC64's xAI block (`SoC64/IP/xAI_VISION_Behavioural`) pairs a vision pipeline with a behavioural AI engine on AHB slot 6 at `0xA000_6000`. The engine's top, `axi_ai_engine_top.v`, contains a register map, an operand FIFO with a three-way source mux, a crossbar to the compute clusters, and a small "microcontroller" that sequences a run.

That microcontroller is a behavioural stand-in. It counts dispatched operand words and raises `finish_pulse` when `words_dispatched == words_target`. It also declares a multi-layer FSM (`LS_LAYER_INIT`, `LS_SKIP`, `LS_WEIGHT_SWAP`, `LS_ALL_DONE`, and so on). In this integration, though, the top ties `.cfg_total_layers(8'd0)`, so only the single-pass path is reachable.

The real AI cores we ship firmware for do run microcode. In the MCU10-class runtime (`edge-sw`), `write_ucode()` writes the program into the broadcast window starting at word `0x100`. The run then starts by setting `EN_UNCTR` (bit 25) in the AI-core control register. The behavioural engine skips all of that.

**Figure 1: Where `ucode_loaded` comes from in the behavioural engine.**

```mermaid
flowchart LR
  CPU["RISC-V core<br/>64-bit AXI"] --> BR["axi_to_ahb_bridge<br/>AXI slot 15"]
  BR --> AHB["ahb_interconnect_16"]
  AHB --> CTRL["ahb_lite_ai_ctrl<br/>AHB slot 6, 0xA000_6000"]
  CTRL --> RM["ai_engine_reg_map<br/>CTRL, CFG0, STATUS"]
  RM -- "cfg_engine_enable<br/>pulse_start" --> UC["ai_engine_microcontroller"]
  UC -- "ucode_loaded<br/>(boot_counter == 8)" --> RM
  UC -- "run_active, finish_pulse" --> FIFO["Operand FIFO and clusters"]
  ROM["No microcode memory<br/>in the behavioural model"] -. "not connected" .-> UC
```

## How It Works
The whole "boot" is these lines in `ai_engine_microcontroller.v`:

```verilog
if (soft_reset || !engine_enable) begin
    ucode_loaded <= 1'b0;
    boot_counter <= 4'd0;
    // ... run state cleared
end else begin
    if (!ucode_loaded) begin
        boot_counter <= boot_counter + 1'b1;
        if (boot_counter == 4'd8)
            ucode_loaded <= 1'b1;
    end
    if (start_cmd && !run_active && ucode_loaded) begin
        run_active       <= 1'b1;
        core_start_pulse <= 1'b1;
        words_target     <= (cfg_vector_len == 16'd0) ? 16'd1 : cfg_vector_len;
    end
end
```

Three consequences follow directly from the RTL:

| Behaviour | What the code does | Why it matters |
|-----------|--------------------|----------------|
| Boot time | Counter runs only while `engine_enable` is set. The bit rises when the counter reaches 8, about nine clocks after enable | Waiting is cheap in sim, so nobody notices it is a timer |
| Re-boot | `soft_reset` or `enable = 0` clears the bit and the counter | Toggling enable forces a fresh wait before the next start |
| Early start | `start_cmd` is ANDed with `ucode_loaded`. An early start is dropped, with no error flag | The run never begins, and `done` never comes |

The register view (`ai_engine_reg_map.v`):

| Register | Offset | Bits used here |
|----------|--------|----------------|
| CTRL | `+0x00` | `[0]` enable, `[1]` irq_en, `[2]` start (pulse), `[3]` soft_reset (pulse), `[8]` clr_done, `[9]` clr_overflow |
| STATUS | `+0x10` | `[0]` busy, `[1]` done (sticky), `[2]` overflow (sticky), `[3]` ucode_loaded, `[31:8]` samples consumed `[23:0]` |

Both sides of the SoC wait the same way. The TB task polls up to 300 times (a CSR read plus 4 clocks per poll), then fails hard:

```systemverilog
do begin
  xai_ai_csr_read(TB_XAI_AI_REG_STATUS, st, resp);
  guard++;
  repeat (4) @(posedge clk);
end while (!st[3] && guard < max_cycles);
tb_check_u32_fatal("AI ucode loaded", {31'd0, st[3]}, 32'h1);
```

The firmware helper in `test_api_methods_common.h` does the same with `AI_STATUS_UCODE` (`0x8`) and a 50,000-iteration loop. Six of the archived xAI CPU tests call it.

**Figure 2: The behavioural boot and run FSM, as the RTL actually behaves.**

```mermaid
stateDiagram-v2
  state "Disabled<br/>ucode_loaded = 0" as OFF
  state "Booting<br/>boot_counter 0 to 8" as BOOT
  state "Ready<br/>ucode_loaded = 1" as READY
  state "Running<br/>run_active = 1" as RUN
  [*] --> OFF
  OFF --> BOOT: CTRL enable = 1
  BOOT --> READY: boot_counter == 8
  BOOT --> BOOT: start pulse dropped
  READY --> RUN: start pulse
  RUN --> READY: words_dispatched == words_target<br/>finish_pulse
  BOOT --> OFF: enable = 0 or soft_reset
  READY --> OFF: enable = 0 or soft_reset
  RUN --> OFF: enable = 0 or soft_reset
```

## Failure / Debug Story
The trap is the start that gets dropped. Suppose firmware writes `CTRL = 0x7` (enable, irq_en and start together) from cold. The register map registers enable and the start pulse on the same clock, so the start reaches the microcontroller while the boot counter is still at 0. The start is dropped. No error bit is set and no IRQ fires. The engine just sits in "Ready" once the counter expires.

What you see is the done-wait timing out. The TB task prints a one-line status dump before it fails:

```text
[TB] AI STATUS on done timeout: busy=%0d done=%0d ucode=%0d ovf=%0d irq_seen=%0d
```

`busy=0 done=0 ucode=1 ovf=0` is the signature of "start never accepted". `ucode=0` means enable was never set, or a soft reset came in between. Neither case points at the compute path. Both point at the order of operations.

An earlier version of this article said that an early start was "accepted" and walked undefined opcodes into an overflow. The RTL does not support that story. There is no program counter to walk, and the start is refused. Overflow in this engine comes from the operand FIFO refusing a valid word: the selected source is valid while the engine is disabled or the FIFO is full. That is a different bug, with a different fix.

There is a second, quieter case worth checking. The standalone IP bench (`AXI_AI_Engine/tb/tb_top.v`) calls `wait_ucode_loaded()` straight after reset, before any CTRL write. Since the counter only runs while enable is set, under the current RTL that wait looks unable to succeed. I have not re-run that bench to confirm it, so I treat it as a review item, not a result. Either way, it shows how easily "loaded" gets read as "true after reset" when the code says "true after enable plus nine clocks".

**Figure 3: Where the start command gets lost.**

```mermaid
sequenceDiagram
  participant FW as Firmware or TB
  participant RM as ai_engine_reg_map
  participant UC as microcontroller
  FW->>RM: CTRL = 0x7 (enable, irq_en, start)
  RM->>UC: engine_enable = 1
  RM->>UC: pulse_start (one clock)
  Note over UC: boot_counter = 0 or 1, ucode_loaded = 0
  Note over UC: start ANDed with ucode_loaded, dropped
  UC->>UC: boot_counter reaches 8, ucode_loaded = 1
  FW->>RM: poll STATUS for done
  RM-->>FW: busy 0, done 0, ucode 1
  Note over FW: done timeout after max polls
```

## What Changed

| Item | Before | After |
|------|--------|-------|
| Meaning of bit 3 | Assumed to mean "program present" | Written down as "boot timer expired after enable" in the behavioural model |
| Start order | Some helpers combine enable and start | Directed AI runs write `CTRL = 0x3`, wait for bit 3, program CFG0, then write `0x7` |
| Firmware | `ai_wait_ucode()` before checks | Same; `ai_start_and_wait()` (which writes enable, irq_en and start together) is only safe after the wait |
| Real microcode | Implied by the bit name | Queued in `OPEN_TASKS.md`: "full FCN/ANN/CNN inference with ucode hex still queued" |
| Observability | None | Deferred list names `ucode_version`, `ucode_crc_ok`, `ucode_pc`, `last_opcode`, `err_code` |
| Error handling | Early start silently dropped | Deferred: "directed tests for legal/illegal mode combinations and microcode error handling" |

**Figure 4: What a real `ucode_loaded` should have to prove before it goes high.**

```mermaid
flowchart TD
  A["Enable engine"] --> B["Load microcode image<br/>(DMA or AHB writes)"]
  B --> C{"Image CRC matches?"}
  C -- "no" --> E["Set err_code, keep ucode_loaded = 0"]
  C -- "yes" --> D{"Version supported?"}
  D -- "no" --> E
  D -- "yes" --> F["ucode_loaded = 1<br/>expose ucode_version"]
  F --> G["Start accepted, ucode_pc visible"]
  G --> H{"Illegal opcode or mode?"}
  H -- "yes" --> I["Stop, set err_code and last_opcode"]
  H -- "no" --> J["Run to done"]
  S["Behavioural model today"] -. "skips B to D" .-> F
```

## Repro / Checklist
From `SoC64/Advanced_RISCV_System/soc` (CVA6-based tree, xAI enabled):

```bash
# Canonical directed run: enable, wait ucode, CFG0, start, 4 operands, golden check
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN

# CSR-level check that includes the ucode_loaded read
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_AI_ENGINE_CSR
```

- [ ] Write enable (`CTRL = 0x3`) as its own write. Poll STATUS bit 3. Only then set the start bit.
- [ ] On a done timeout, read the dump: `busy=0 done=0 ucode=1` means the start was never accepted.
- [ ] After any soft reset or enable toggle, wait for bit 3 again.
- [ ] Do not wait for bit 3 before enable has been written. It cannot rise.
- [ ] For each "ready" bit, write one sentence saying what sets it, in the integration doc.
- [ ] Keep two separate tests once real microcode arrives: "ucode loads and validates" and "ucode executes correctly".

## Lessons
1. **A status bit is a contract, and its name is the first line of that contract.** `ucode_loaded` names a promise that the behavioural model does not keep. Say so where people read the register map.
2. **Silent drops are the most expensive behaviour to debug.** An early start that is refused with no error flag shows up as a timeout thousands of cycles later. A sticky "start rejected" bit would have pointed straight at it.
3. **Keep the protocol even when the stub makes it trivial.** Waiting nine clocks feels pointless, but firmware that waits correctly against the stub will also wait correctly against real microcode loading.
4. **Know your timeout signature.** busy/done/ucode/overflow in one dump line tells you which stage refused the work.
5. **Name the gap in the backlog with concrete CSRs.** `ucode_crc_ok`, `ucode_pc` and `err_code` turn "real ucode later" into an interface someone can review today.
6. **Declared is not reachable.** The layer FSM looks impressive, but with `cfg_total_layers` tied to 0 it never runs here. Read the top-level ties before quoting features.

## CTA
Pick the "ready" or "loaded" bit in your accelerator's STATUS register. Write one sentence: "This bit goes high when ______." If the honest answer is "a counter expired", label it as a stub in the integration doc and add the bits real silicon will need.
