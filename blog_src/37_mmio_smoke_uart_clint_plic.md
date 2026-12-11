# MMIO Smoke Across UART CLINT PLIC Before Custom IP: My Experiences From The Past: Sweat To Register To Reality

**Category:** Software Emulation / Platform Bring-up · **Level:** Intermediate · **Read time:** 8 min
**Related:** [32 QEMU peripheral island](32-qemu-peripheral-island.html) · [36 Custom MyUART on QEMU](36-custom-myuart-qemu.html) · [39 QEMU smoke-app matrix](39-qemu-smoke-app-matrix.html) · 80 QEMU virt UART hello · 116 PLIC source map wiring · 118 CLINT timer MTIP path · 122 QEMU CLINT MMIO restore · 143 Sanity precheck first test

## Hook
Before any vision, CNN or SPI model gets blamed, one bare-metal binary has to prove that the boring parts of the platform answer: the console UART, the CLINT and the PLIC.
`mmio_smoke` does that in four steps, restores every register it touches, and ends with one `OVERALL` line. It is gate zero for every QEMU change we make.

## At a Glance
- **Problem:** after a `virt.c` edit or a QEMU rebase, a broken platform register looks exactly like a broken custom device.
- **Approach:** write-readback on registers whose behaviour is fixed by the platform: UART `SCR` and `LCR`, CLINT `msip` and `mtimecmp`, PLIC priority, enable and threshold. Optional GPIO step behind a build flag.
- **Design rule:** read the original value, change it in a known way, read back, compare, restore.
- **Result:** default log is `pass=3 fail=0 OVERALL PASS` with GPIO skipped. The test proves the registers exist and hold values. It does not prove interrupts are delivered.

## Context
The app is `SoC64/QEMU/soc64_baremetal/mmio_smoke/`, number 2 in the recommended bring-up order after the UART console app. It runs on stock QEMU `virt` with `-bios none`, so it executes in M-mode on hart 0 with interrupts disabled.

| Block | Base | Registers probed |
|-------|------|------------------|
| UART0 (ns16550) | `0x1000_0000` | `LSR` (read), `SCR +0x07`, `LCR +0x03` |
| CLINT / ACLINT | `0x0200_0000` | `msip` hart 0 `+0x0000`, `mtimecmp` hart 0 `+0x4000/+0x4004`, `mtime` `+0xBFF8/+0xBFFC` (read) |
| PLIC | `0x0C00_0000` | priority source 1 `+0x000004`, pending word 0 `+0x001000` (read), enable hart 0 M `+0x002000`, threshold hart 0 M `+0x200000` |
| GPIO (optional) | `GPIO_BASE` | `VALUE +0x00`, `DIR +0x04` |

**Figure 1: What the smoke touches.**
```mermaid
flowchart LR
    CPU["rv64 hart 0<br/>M-mode, -bios none"] --> U["UART0 ns16550<br/>0x1000_0000"]
    CPU --> C["CLINT<br/>0x0200_0000"]
    CPU --> P["PLIC<br/>0x0C00_0000"]
    CPU -.->|"only if GPIO_BASE set"| G["GPIO<br/>e.g. soc64-gpio 0x1000_0500"]
    CPU -.->|"not touched"| X["Custom island<br/>SPI, vision, CNN, LLM GEMM"]
    U --> LOG["Console: step lines<br/>summary, OVERALL"]
```

## How It Works
Every step follows the same pattern. The UART one, for example:

```c
// mmio_smoke.c
scr_before = UART_SCR;
UART_SCR = (uint8_t)(scr_before ^ 0xA5U);
scr_after = UART_SCR;
lcr_before = UART_LCR;
UART_LCR = lcr_before ^ 0x08U;
lcr_after = UART_LCR;
UART_LCR = lcr_before; /* restore */
...
if (scr_after == (uint8_t)(scr_before ^ 0xA5U) && lcr_after == (uint8_t)(lcr_before ^ 0x08U)) {
    uart_puts("[MMIO] UART TEST_PASS\n");
```

| Step | Write | Check | Restore |
|------|-------|-------|---------|
| 1 UART | `SCR ^= 0xA5`, `LCR ^= 0x08` | both read back as written | `LCR` restored immediately (it is the console) |
| 2 CLINT | `msip ^= 1`, `mtimecmp_lo += 0x1000` | both read back as written | `msip`, `mtimecmp` lo and hi |
| 3 PLIC | priority[1] = 1, enable \|= bit 1, threshold = 0 | all three read back | all three |
| 4 GPIO | `DIR \|= 1`, `VALUE ^= 1` | `VALUE` reads back toggled | `VALUE`, `DIR` |

`mtime` and PLIC pending are read and printed, not checked.

**Figure 2: The probe-and-restore pattern.**
```mermaid
sequenceDiagram
    participant A as mmio_smoke
    participant R as Platform register
    participant U as UART0 log
    A->>R: read original
    A->>R: write original XOR mask
    A->>R: read back
    A->>A: compare with expected
    A->>R: write original
    A->>U: before and after values
    A->>U: TEST_PASS or TEST_FAIL
```

## Failure / Debug Story
The first version of this post said the PLIC enable wrote the wrong hart mask and "pending never rose". This test cannot observe that. It never raises an interrupt and never checks pending; it only reads pending once and prints it. The story did not fit the test, so it is gone. The real lessons from the code are about what a smoke like this can and cannot claim.

**Context index is the trap.** On QEMU `virt`, PLIC context 0 is hart 0 M-mode and context 1 is hart 0 S-mode. Enable words are at `0x2000 + 0x80 × context` and thresholds at `0x200000 + 0x1000 × context`. The app uses context 0, which is right for `-bios none`. Under OpenSBI and Linux, the same addresses belong to a context the kernel does not use. A write-readback still passes there, because the register exists, but no interrupt would ever reach the kernel.

**The optional GPIO step has two gotchas.**
1. The README example builds with `-DGPIO_BASE=0x10112000UL`. Nothing is mapped there in our `virt` tree. Our `soc64-gpio` model sits at `0x1000_0500`, with `DATA` at `0x00` and `DIR` at `0x04`, which is exactly the layout the step expects.
2. The Makefile's `run` target depends only on the ELF, and the ELF depends only on the source files. `make run EXTRA_CFLAGS=...` after a normal build reuses the old binary. The GPIO step stays skipped and the log still says `OVERALL PASS`. Run `make clean` first.

**Figure 3: What a green mmio_smoke does and does not prove.**
```mermaid
flowchart TD
    G["OVERALL PASS"] --> Y1["Proven: registers decode at the expected bases"]
    G --> Y2["Proven: values hold and restore"]
    G --> N1["Not proven: msip or mtimecmp raise an interrupt"]
    G --> N2["Not proven: PLIC routes a source to a hart"]
    G --> N3["Not proven: mtime advances"]
    G --> N4["Not proven: GPIO, unless rebuilt with GPIO_BASE"]
    N1 --> NEXT["Follow-up tests: timer IRQ, PLIC claim and complete,<br/>mtime monotonic"]
    N2 --> NEXT
    N3 --> NEXT
```

## What Changed

| Item | Original post | Repo today |
|------|---------------|------------|
| Failure story | wrong PLIC hart mask, pending never rose | not observable by this test; removed |
| PLIC scope | "fixed enable word offset per virt spec" | context 0 (hart 0 M) used; restore after probe |
| GPIO step | "optional via flag" | correct layout for `soc64-gpio`; README example base is unmapped; needs `make clean` |
| Path | `apps/mmio_smoke` | `soc64_baremetal/mmio_smoke` (README still says `apps/`) |
| Role | "gate zero" | listed in `OPEN_TASKS.md` Priority 0: keep passing after any `virt.c` memmap or IRQ change |

**Figure 4: Where mmio_smoke sits in a QEMU change.**
```mermaid
flowchart LR
    E["Edit virt.c or rebase QEMU"] --> B["Rebuild QEMU"]
    B --> M{"mmio_smoke<br/>OVERALL PASS?"}
    M -->|"no"| F["Fix platform first<br/>custom IP is noise"]
    M -->|"yes"| GP["Rebuild with GPIO_BASE=0x10000500<br/>after make clean"]
    GP --> D["Device smoke apps"]
    D --> L["Linux boot check"]
```

## Repro / Checklist
From `SoC64/QEMU/soc64_baremetal/mmio_smoke`:

```bash
make
make run                     # expect: summary pass=3 fail=0, GPIO TEST_SKIP, OVERALL PASS

make clean
make run EXTRA_CFLAGS="-DGPIO_BASE=0x10000500UL"   # soc64-gpio in the vendored virt tree
```

- Run after every QEMU rebase and every `virt.c` memmap or IRQ edit.
- Restore every register, starting with the console `LCR`, or the rest of the log is garbage.
- Log before and after values for every probe, not only the verdict.
- Name the PLIC context explicitly in code and in the log.
- Treat a passing write-readback as "the register exists". Add separate tests for delivery.

## Lessons
1. Prove the platform before blaming custom IP. If CLINT fails, nothing above it is worth debugging.
2. Probe, compare, restore. A smoke that leaves the console reconfigured breaks the next step.
3. Write-readback proves decode and storage, not behaviour. Say which one your test proves.
4. Build flags without a rebuild dependency produce stale binaries that pass. Make the flag a prerequisite or always clean.
5. Example addresses in READMEs must be real on your tree. A wrong example is worse than none.

## CTA
Look at your platform smoke test and write two lists: what a PASS proves and what it does not. Put the second list in the test's README. It will save the next engineer a day of trusting a green log for the wrong reason.
