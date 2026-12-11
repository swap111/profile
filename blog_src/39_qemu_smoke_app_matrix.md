# QEMU Smoke-App Matrix One Makefile Per Peripheral: My Experiences From The Past: Sweat To Register To Reality

**Category:** Software Emulation / Test Strategy · **Level:** Intermediate · **Read time:** 9 min
**Related:** [31 ResNet50 RVV smoke](31-resnet50-rvv-qemu-smoke.html) · [32 QEMU peripheral island](32-qemu-peripheral-island.html) · [33 RVV MAC smoke](33-rvv-mac-smoke-golden.html) · [35 DMS classifier smoke](35-dms-classifier-smoke.html) · [36 Custom MyUART](36-custom-myuart-qemu.html) · [37 MMIO smoke](37-mmio-smoke-uart-clint-plic.html) · [38 SPI flash slave](38-qemu-spi-flash-slave.html) · 115 QEMU LPDDR CSR smoke · [17 Regression summary signal to noise](17-regression-summary-signal-to-noise.html)

## Hook
Our QEMU bring-up is 22 small bare-metal apps, each with its own Makefile and the same two commands: `make`, `make run`.
When one breaks, it breaks alone. That is the point of a matrix. The cost is that 22 independent apps drift independently, and a matrix nobody runs as a whole hides that drift as well as a monolith hides bugs.

## At a Glance
- **Problem:** one bare-metal "test everything" image fails as a whole and tells you little about which peripheral or kernel is wrong.
- **Approach:** one directory per peripheral, kernel or model under `SoC64/QEMU/soc64_baremetal/`, a shared log convention (`step=N`, `TEST_PASS/FAIL`, `summary`, `OVERALL`), and a documented run order.
- **Reality check:** 14 apps print an `OVERALL` line; 2 are interactive; 2 default to `OVERALL FAIL` on purpose. There is no shared `riscv_arch.mk` and no shared linker fragment: 22 linker scripts, 12 distinct by content.
- **Result:** fault isolation works. Three custom-peripheral apps cannot pass on the vendored QEMU tree today, and no CI job runs the matrix yet.

## Context
The catalog README names the run order: console first, then platform MMIO, then RVV math, then models, then custom peripherals. Every automated app ends with `OVERALL PASS` or `OVERALL FAIL`.

| Tier | Apps | Default verdict |
|------|------|-----------------|
| Console | `uart_0` | interactive |
| Platform | `mmio_smoke` | PASS (GPIO step skipped) |
| Vector math | `rvv_mac_smoke` | PASS |
| Models | `resnet50_smoke`, `tflite_classify_smoke`, `llama2_smoke`, `dms_smoke`, `face_embed_smoke` | resnet50 FAIL (intentional), tflite FAIL unless exported with `--no-fail-case`, others PASS |
| Custom peripherals | `soc64_uart`, `ahb_uart_smoke`, `spi_smoke`, `i2c_smoke`, `lpddr_csr_smoke`, `dma_smoke`, `vision_smoke`, `cnn_accel_smoke` | `soc64_uart` interactive, others PASS |
| Not in the catalog | `soc64_gpio`, `soc64_spi`, `fall_detection_soc64_qemu`, `soc64_alexa_ww_qemu_migrated`, `soc64_dms_qemu_migrated`, `soc64_amb_microcode_test_qemu` | per app |

**Figure 1: The bring-up ladder.**
```mermaid
flowchart TB
    T0["uart_0<br/>console echo"] --> T1["mmio_smoke<br/>UART, CLINT, PLIC"]
    T1 --> T2["rvv_mac_smoke<br/>scalar vs RVV"]
    T2 --> T3["Model apps<br/>resnet50, tflite, llama2, dms, face_embed"]
    T3 --> T4["Custom peripheral apps<br/>MyUART, AHB UART, SPI, I2C,<br/>LPDDR CSR, DMA, vision, CNN"]
    T4 --> T5["Linux boot check"]
```

## How It Works
Each app is self-contained: `startup.S`, a linker script, `main.c` and a Makefile with overridable defaults.

```make
# typical app Makefile (resnet50_smoke)
ISA ?= rv64gcv
ABI ?= lp64d
QEMU ?= ../../qemu/build/qemu-system-riscv64
QEMU_MACHINE ?= virt
QEMU_CPU ?= rv64,v=true,vlen=256,elen=64
QEMU_MEM ?= 128M
...
run: $(TARGET).elf
	$(QEMU) -machine $(QEMU_MACHINE) -cpu $(QEMU_CPU) -m $(QEMU_MEM) -nographic -bios none -kernel $(TARGET).elf
```

Peripheral apps take their bases from one header, `SoC64/QEMU/peripherals/include/soc64_virt_mmio_map.h` (`SOC64_VIRT_SPI0_BASE`, `SOC64_VIRT_DMA_BASE`, and so on). Known-answer models make stale registers obvious: the simple SPI returns `(tx ^ 0xA5) + 1`, and the I2C fake device at address `0x50` returns `0x5A000000 | tx`.

| Convention | Form | Purpose |
|------------|------|---------|
| Step line | `[APP] step=N ...` | locate the failing step |
| Case verdict | `TEST_PASS` / `TEST_FAIL` | per-check result |
| Summary | `summary pass=<N> fail=<M>` | counts |
| Final | `OVERALL PASS` / `OVERALL FAIL` | one line for a script |

**Figure 2: One app's lifecycle.**
```mermaid
sequenceDiagram
    participant D as Developer or CI
    participant MK as App Makefile
    participant Q as qemu-system-riscv64
    participant A as App on virt
    D->>MK: make
    MK->>MK: gcc -march rv64gcv, own linker script
    D->>MK: make run
    MK->>Q: -machine virt -cpu QEMU_CPU -bios none -kernel app.elf
    Q->>A: start at reset vector
    A->>Q: UART0 step lines and TEST verdicts
    A->>Q: summary and OVERALL line
    Q-->>D: console log
```

## Failure / Debug Story
The first version of this post said every app includes a shared `riscv_arch.mk` and that a common `linker.ld` fragment was extracted after one bad script broke an app. Neither is in the repo. Each app carries its own linker script. By content hash there are 12 distinct scripts across 22 files; the largest family is 7 identical copies (six peripheral apps plus `tflite_classify_smoke`).

That independence is what makes the matrix localise failures. It is also why drift goes unnoticed. Auditing the matrix against the vendored QEMU tree for this post:

| App | Expects | Vendored `virt.c` | Can it pass today? |
|-----|---------|-------------------|--------------------|
| `dma_smoke` | `soc64-dma` at `0x1000_0500` | DMA block is `#if 0`; GPIO owns `0x1000_0500` | no |
| `ahb_uart_smoke` | `soc64-ahb-uart` at `0x1000_0900`, loopback | model not in the tree | no |
| `spi_smoke` | `soc64-spi` at `0x1000_0300` (CTRL, STATUS, CLKDIV, TXDATA `0x0C`, RXDATA `0x10`) | `0x1000_0300` is the SSI master (TXDATA `0x08`, CS `0x10`); `soc64-spi` maps at `0x0` | no |
| `vision_smoke` | one of four image modes | mode is a compile-time constant in `soc64_vision.c` | one mode per QEMU build |
| `llama2_smoke` | `QEMU ?= /usr/bin/qemu-system-riscv64` | system QEMU, not the vendored build | only if the system QEMU has the LLM GEMM model |

Two more inconsistencies: the README's bring-up order lists `rvv_mac_smoke` twice, and several per-app READMEs still give `SoC64/QEMU/apps/<name>` paths that no longer exist.

**Figure 3: The same matrix, two QEMU builds.**
```mermaid
flowchart LR
    subgraph PK["QEMU built from the patch kit"]
        P1["spi_smoke PASS"]
        P2["dma_smoke PASS"]
        P3["ahb_uart_smoke PASS"]
    end
    subgraph VT["Vendored qemu tree"]
        V1["spi_smoke hits SSI master<br/>wrong register map"]
        V2["dma_smoke hits GPIO<br/>DMA disabled"]
        V3["ahb_uart_smoke hits nothing<br/>no model"]
    end
    H["soc64_virt_mmio_map.h<br/>one set of bases"] --> PK
    H --> VT
```

## What Changed

| Item | Original post | Repo today |
|------|---------------|------------|
| App count | "thirteen apps" | 22 directories; 16 in the catalog table, 17 entries in the run order (one duplicate) |
| Location | `SoC64/QEMU/apps/<name>/` | `SoC64/QEMU/soc64_baremetal/<name>/` |
| Shared build include | `riscv_arch.mk` | none; each Makefile is standalone |
| Shared linker fragment | "extracted" | none; 12 distinct linker scripts |
| QEMU binary | "pinned" | `../../qemu/build/qemu-system-riscv64` in most apps; `/usr/bin/...` in `llama2_smoke`; hard-coded with `-cpu rv64` in `soc64_spi` and `soc64_gpio` |
| CI | implied | `OPEN_TASKS.md`: "Add CI job for bare-metal smoke apps" still open |

**Figure 4: Turning the folder into a matrix job.**
```mermaid
flowchart TD
    L["List app dirs with an OVERALL line"] --> B["Build QEMU once<br/>record its git hash"]
    B --> R["For each app: make clean, make, make run<br/>with a timeout"]
    R --> G["grep OVERALL line"]
    G --> E{"matches expected verdict<br/>for this app?"}
    E -->|"yes"| P["row PASS"]
    E -->|"no"| F["row FAIL"]
    E -->|"no OVERALL line"| U["row UNKNOWN = FAIL"]
    P --> S["Matrix summary<br/>app x expected x actual"]
    F --> S
    U --> S
```

The expected verdict per app matters: `resnet50_smoke` and default `tflite_classify_smoke` pass the matrix only when they print `OVERALL FAIL`.

## Repro / Checklist
From `SoC64/QEMU/soc64_baremetal`:

```bash
# Which apps can be scored automatically
grep -l "OVERALL" */*.c

# Run one app
cd mmio_smoke && make clean && make && make run

# Override the vector length for any RVV app
cd ../rvv_mac_smoke && make run QEMU_CPU="rv64,v=true,vlen=512,elen=64"
```

Each `make run` parks the hart after the summary, so wrap it with a timeout when scripting.

- One app per peripheral, kernel or model. Never add a second feature to an existing smoke app.
- Every automated app prints exactly one `OVERALL` line.
- Keep an expected-verdict table next to the matrix. "PASS" is not always the right answer.
- Build the matrix against one named QEMU build and record its revision in the log.
- Factor out what must not drift (linker memory map, startup, QEMU path) or audit it on every change.

## Lessons
1. A matrix localises failures. A monolith localises nothing.
2. Independence has a cost: 22 Makefiles, 12 linker scripts and 3 QEMU invocations drift independently.
3. A shared header for bases is necessary but not sufficient. The emulator build must match it.
4. A matrix without an expected-verdict column will flag your intentional-negative tests as failures, or worse, teach people to ignore red.
5. A folder of apps becomes a regression only when something runs all of them and writes one summary.

## CTA
If you have a folder of smoke apps, write the expected verdict for each one in a table, then run them all against one emulator build. Count how many disagree with the table. That number is your drift, and it is usually not zero.
