# Observability CSR Design: What to Expose Before You Need It: My Experiences From The Past: Sweat To Register To Reality

**Category:** CSR Architecture / Debuggability · **Level:** Advanced · **Read time:** 10 min
**Related:** [09 IRQ done vs sticky done](09-irq-done-sticky-done-debug.html) · [10 ucode_loaded vs real ucode](10-ucode-loaded-vs-real-ucode.html) · [18 Status register truthiness](18-status-register-truthiness.html) · [25 Deferred work discipline](25-deferred-work-open-tasks-discipline.html) · 104 Vision pipeline CSR map

## Hook
Our behavioural AI engine reports its own capability in a register called HW_CAP. At the default size of 131,072 MACs and 500 MHz, the RTL's arithmetic puts **0** in the MAC-count field and **244** in the clock field.
Nothing is broken. The fields are 8 bits wide and the values are taken modulo 256. An observability register that cannot hold the value it observes is worse than no register, because it looks like an answer.

## At a Glance
- **Problem:** when an AI run times out, the debugger has four STATUS bits, a sample counter and a capability word. The questions people actually ask (where did the microcode stop, which opcode, which fault) have no register.
- **Root cause:** observability was added for bring-up convenience, not designed. Some fields truncate silently; some events (a start before ready) leave no trace.
- **Fix:** a short list of design rules (read-only, no side effects on read, sticky on error, wide enough, every silent drop gets a sticky bit) and a deferred CSR list in `OPEN_TASKS.md`: `ucode_version`, `ucode_crc_ok`, `ucode_pc`, `last_opcode`, `err_code`.
- **Result:** the later SoC64 AI core in the same family applied these rules: sticky "start dropped" and "zero beats" bits, a debug read port for weight and operand memories, and status registers documented as "live, not latched".

## Context
The xAI behavioural AI engine sits at `0xA000_6000` (AHB slot 6) of the archived SoC64-M SoC. Its register map is `SoC64/IP/xAI_VISION_Behavioural/AXI_AI_Engine/rtl/ai_engine_reg_map.v`. All reads are combinational and side-effect free; undecoded offsets return `0xDEAD_BEEF`.

**Figure 1: What the engine exposes today.**
```mermaid
flowchart LR
    MC["Microcontroller<br/>ucode_loaded, layer FSM"] --> ST["STATUS 0x10<br/>busy, done, ovf, ucode, samples 23..0"]
    FIFO["Operand FIFO"] -->|"overflow sticky"| ST
    CNT["samples_consumed"] --> ST
    CNT --> SA["SAMPLES 0x1C<br/>32-bit"]
    PAR["Parameters<br/>MAC_UNITS, CORE_CLK_MHZ"] --> HC["HW_CAP 0x20<br/>clk 8b, macs 8b, tops_x10 16b"]
    MC --> LS["LAYER_STATUS 0x34<br/>layer_done, total, current"]
    DS["done and overflow sticky"] --> CT["CTRL 0x00 readback<br/>bits 9, 8"]
    ST --> DBG["Timeout dump<br/>xai_ai_wait_done"]
    SA -.->|"not in the dump"| DBG
```

## How It Works
The observability registers as the RTL packs them:

| Offset | Register | Packing | Notes |
|--------|----------|---------|-------|
| `0x00` | CTRL (read) | `{22'd0, overflow_sticky, done_sticky, 4'd0, irq_en, enable}` | stickies visible here too |
| `0x10` | STATUS | `{samples[23:0], 4'd0, ucode_loaded, overflow_sticky, done_sticky, busy}` | one read = state plus progress |
| `0x1C` | SAMPLES | `samples_consumed[31:0]` | full-width counter |
| `0x20` | HW_CAP | `{CORE_CLK_MHZ % 256, MAC_UNITS % 256, HW_TOPS_X10 % 65536}` | modulo packing |
| `0x34` | LAYER_STATUS | `{15'd0, layer_done, total_layers[7:0], current_layer[7:0]}` | added with the 25 May 2026 upgrade |
| other | undecoded | `0xDEAD_BEEF` | a deliberate "you missed the map" marker |

`HW_TOPS_X10 = (MAC_UNITS * 2 * CORE_CLK_MHZ * 10) / 1000000`, computed as an integer localparam.

On a wait timeout the TB prints the state it has:

```systemverilog
$display("[TB] AI STATUS on done timeout: busy=%0d done=%0d ucode=%0d ovf=%0d irq_seen=%0d",
         st[0], st[1], st[3], st[2], saw_irq);
$fatal(1, "[FAIL] AI run done timeout after %0d polls (irq_seen=%0d)", guard, saw_irq);
```

**Figure 2: A fault handler with today's registers (sketch).**
```mermaid
sequenceDiagram
    participant ISR as Firmware fault path
    participant AI as AI engine CSRs
    participant LOG as UART log
    ISR->>AI: read STATUS 0x10
    ISR->>AI: read SAMPLES 0x1C
    ISR->>AI: read LAYER_STATUS 0x34
    ISR->>LOG: busy, done, ovf, ucode, samples, layer
    Note over ISR,AI: no PC, no opcode, no error code to read yet
    ISR->>AI: CTRL write clear done and clear overflow
```

A firmware sketch using the real macros from `software/drivers/test_api_methods_common.h` (the SAMPLES and LAYER_STATUS offsets are from the register map; the driver header defines SAMPLES but not LAYER_STATUS):

```c
uint32_t st = mmio32_read(AHB_AON_BASE + AI_REG_STATUS);
uint32_t n  = mmio32_read(AHB_AON_BASE + AI_REG_SAMPLES);
uart_puts("AI fault st=0x"); uart_puthex32(st);
uart_puts(" samples=0x");    uart_puthex32(n); uart_putc('\n');
mmio32_write(AHB_AON_BASE + AI_REG_CTRL,
             AI_CTRL_ENABLE | AI_CTRL_IRQ_EN | AI_CTRL_CLR_DONE | AI_CTRL_CLR_OVF);
```

## Failure / Debug Story
**A capability register that rounds to nothing.** Work the HW_CAP formula for the two shapes this engine is built in:

**Figure 3: HW_CAP for the IP default and the SoC fast-sim shape.**
```mermaid
flowchart TD
    D["IP default<br/>8 x 8 x 2048 = 131072 MACs, 500 MHz"] --> D1["clk field = 500 mod 256 = 244"]
    D --> D2["macs field = 131072 mod 256 = 0"]
    D --> D3["tops_x10 = 1310, fits in 16 bits"]
    F["SoC fast-sim<br/>2 x 2 x 8 = 32 MACs, 500 MHz"] --> F1["clk field = 244"]
    F --> F2["macs field = 32"]
    F --> F3["tops_x10 = 320000 / 1000000 = 0"]
    D1 --> W["Firmware banner prints plausible<br/>but wrong capability"]
    D2 --> W
    F3 --> W
```

The SoC tests only print HW_CAP (`tc_xai_ai_engine_csr` shows `AI HW_CAP = 0x...`; the firmware mirror prints it over UART). Nobody checks it against the parameters, so the truncation is invisible unless you do the arithmetic.

**A counter you have but do not dump.** `xai_ai_wait_done` prints four STATUS bits and `irq_seen`, but not SAMPLES, although STATUS already carries the low 24 bits of the count. The golden test shows what that costs. After a passing result compare it reads SAMPLES and, if it is not 4, prints `[TB][INFO] AI SAMPLES CSR=... (RESULT golden OK; count implied by model)`; if the overflow sticky is set it prints a `[TB][WARN]` and continues. Both branches are the test admitting that the registers and the result can disagree, without a register that says why.

**Events that leave no trace.** A start written before `ucode_loaded` is high is ignored by the microcontroller. A CTRL write without byte-lane-0 strobe changes nothing. Neither sets a bit.

**What the later AI core did.** The SoC64 AI core documented in `ai-engine/.../AI_ENGINE_DOCS/RTL/CSR_MAP.md` answers each of these:

- its DMA channel STATUS has a sticky `start_miss` ("a SOFTWARE start landed on a busy channel and was dropped") and a sticky `zero_beats` (a start found BEATS = 0 and did nothing), added on 2026-10-01 with the note "behaviour unchanged, only made visible";
- a `DBG_RD` register (`+0x1C20`) drives the weight and operand memory read ports while the sequencer is stopped, so their contents can be read back 16 bits at a time;
- undecoded debug-page offsets read 0 and ignore writes (since 2026-09-30; before that they aliased a real register);
- the array status registers are documented as "live, not latched — `soc_irq` is what latches".

## What Changed

| Rule | xAI behavioural engine | Later AI core, deferred list, or recommendation |
|------|------------------------|-------------------------|
| Reads have no side effects | yes (combinational read path) | yes for CSRs; the output stream window is a FIFO pop, documented as such |
| Every silent drop gets a sticky bit | start-before-ready leaves no trace | `start_miss`, `zero_beats` sticky, W1C |
| Fields wide enough for the value | HW_CAP clk and MAC fields are 8-bit modulo | recommendation: size fields from the largest parameter set |
| Live vs latched documented | in code only | stated in the CSR map |
| Microcode position and faults | none | deferred: `ucode_version`, `ucode_crc_ok`, `ucode_pc`, `last_opcode`, `err_code` |
| Memory contents readable for debug | no | `DBG_RD` debug read port |
| Timeout dump covers every observability CSR | STATUS bits only | recommendation: add SAMPLES and LAYER_STATUS |

**Figure 4: From four bits to a debug contract.**
```mermaid
flowchart LR
    A["Today: busy, done, ovf, ucode,<br/>samples, layer, HW_CAP"] --> B["Rule pass:<br/>width, side effects, sticky drops"]
    B --> C["Deferred CSRs in OPEN_TASKS:<br/>ucode_version, ucode_crc_ok,<br/>ucode_pc, last_opcode, err_code"]
    C --> D["Freeze on error:<br/>capture PC and opcode at fault"]
    D --> E["Timeout dump and fault ISR<br/>read every one of them"]
```

## Repro / Checklist
From `ASIC_RTL/` of the archived tree (pass `XAI_PKG_ROOT`/`MIPI_CSI2_ROOT` explicitly after the archive move):

```bash
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_AI_ENGINE_CSR SIM_PLUSARGS="+NO_VCD"   # prints HW_CAP
make simulate-directed-only XAI_VISION=1 TESTCASE=TESTCASE_XAI_NN_SIMPLE_CNN SIM_PLUSARGS="+NO_VCD"   # SAMPLES INFO / overflow WARN branches
grep -n "HW_CAP\|DEAD_BEEF\|LAYER_STATUS" ../../../IP/xAI_VISION_Behavioural/AXI_AI_Engine/rtl/ai_engine_reg_map.v
```

- For each capability or counter field, compute the value at the largest parameter set. If it does not fit, widen it or saturate it, and say which.
- Every condition where hardware ignores a command should set a sticky, write-1-to-clear bit.
- Keep reads side-effect free. If a window pops on read, name it a FIFO and keep it away from debug dumps.
- Every wait-task timeout and every firmware fault path reads all observability CSRs, not just STATUS.
- Write down which registers are live and which latch, next to the register table.
- Bring the first timeout log to the architecture review; it is the best argument for a new CSR.

## Lessons
1. Observability is cheapest before tapeout. Every register on this list costs a few flops now and a respin later.
2. A field that truncates silently is a wrong answer with good formatting.
3. Silent drops are the hardest bugs to see. A sticky "this was ignored" bit turns them into a single read.
4. Read what you already have. SAMPLES existed; the timeout dump did not print it.
5. Document live vs latched. It decides whether a snapshot means "now" or "since the last clear".

## CTA
List your last three debug sessions on an accelerator. For each, write the register that would have cut the time in half. Put those names in the IP spec today, even if the implementation waits for the next phase.
