# QEMU Peripheral Island Without Breaking Virtio: My Experiences From The Past: Sweat To Register To Reality

**Category:** Software Emulation / Memory Map · **Level:** Intermediate · **Read time:** 9 min
**Related:** [36 Custom MyUART on QEMU](36-custom-myuart-qemu.html) · [37 MMIO smoke UART/CLINT/PLIC](37-mmio-smoke-uart-clint-plic.html) · [38 QEMU SPI flash slave](38-qemu-spi-flash-slave.html) · [39 QEMU smoke-app matrix](39-qemu-smoke-app-matrix.html) · 71 QEMU SoC64 GPIO driver · 106 QEMU vision smoke model · [12 Register offset change management](12-register-offset-change-management.html)

## Hook
We gave our custom QEMU devices one rule: live between `0x1000_0300` and `0x1000_0AFF`, and never touch virtio at `0x1000_1000`.
The rule held. What did not hold was the copy of the rule inside the QEMU tree we actually build. Two devices share `0x1000_0500`, one device maps at address zero, and one is missing.

## At a Glance
- **Problem:** we needed SoC64 peripheral models (SPI, I2C, DMA, LPDDR CSR, vision, CNN accelerator, AHB UART, LLM GEMM) on the stock RISC-V `virt` machine, without disturbing the Linux boot path.
- **Design:** a 0x100-byte slot per device in an "island" below virtio, documented in one header (`soc64_virt_mmio_map.h`) and applied by an additive patch kit.
- **What drifted:** the vendored `virt.c` maps GPIO and DMA both at `0x1000_0500` (DMA instantiation is `#if 0`), comments out the `VIRT_SoC64_SPI` row so `soc64-spi` maps at `0x0`, and has no AHB UART.
- **Result:** virtio is untouched in both. The patch kit is the reference map; the merged tree needs a map audit before any new device.

## Context
QEMU's `virt` machine puts UART0 at `0x1000_0000` (size `0x100`) and the virtio-mmio transports at `VIRT_VIRTIO = 0x1000_1000`. The gap in between is unused by the stock machine. Our island lives there.

| Device | QEMU type | virt base | ASIC base (for a future 1:1 machine) |
|--------|-----------|-----------|--------------------------------------|
| UART0 (stock) | ns16550 | `0x1000_0000` | n/a |
| MyUART (team) | `myuart` | `0x1000_0200` | n/a |
| SPI0 | `soc64-spi` | `0x1000_0300` | AHB (future) |
| I2C0 | `soc64-i2c` | `0x1000_0400` | AHB (future) |
| DMA CSR | `soc64-dma` | `0x1000_0500` | `0x9000_0000` |
| LPDDR CSR | `soc64-lpddr-csr` | `0x1000_0600` | `0x9000_1000` |
| Vision | `soc64-vision` | `0x1000_0700` | `0xA000_5000` |
| CNN accel | `soc64-cnn-accel` | `0x1000_0800` | `0xA000_6000` |
| AHB UART | `soc64-ahb-uart` | `0x1000_0900` | `0xA000_1000` |
| LLM GEMM | `soc64-llm-gemm` | `0x1000_0A00` | `0xA000_7000` |
| virtio (stock) | virtio-mmio | `0x1000_1000` | n/a |

**Figure 1: The island in the virt map (patch-kit view).**
```mermaid
flowchart TB
    U0["0x1000_0000 UART0 ns16550 (stock)"]
    MU["0x1000_0200 MyUART"]
    SPI["0x1000_0300 SPI0"]
    I2C["0x1000_0400 I2C0"]
    DMA["0x1000_0500 DMA CSR"]
    LP["0x1000_0600 LPDDR CSR"]
    VIS["0x1000_0700 Vision"]
    CNN["0x1000_0800 CNN accel"]
    AU["0x1000_0900 AHB UART"]
    LLM["0x1000_0A00 LLM GEMM"]
    GAP["0x1000_0B00 to 0x1000_0FFF free"]
    VIO["0x1000_1000 virtio-mmio (stock, untouched)"]
    U0 --> MU --> SPI --> I2C --> DMA --> LP --> VIS --> CNN --> AU --> LLM --> GAP --> VIO
```

## How It Works
The header is the single list of bases for guest code:

```c
// SoC64/QEMU/peripherals/include/soc64_virt_mmio_map.h
/* All blocks are placed below 0x10001000 (VIRTIO) so Linux virtio boot is unaffected. */
#define SOC64_VIRT_SPI0_BASE        0x10000300UL
#define SOC64_VIRT_I2C0_BASE        0x10000400UL
#define SOC64_VIRT_DMA_BASE         0x10000500UL
...
#define SOC64_VIRT_LLM_GEMM_BASE    0x10000A00UL
```

The patch kit is additive. It copies device sources into `hw/misc` or `hw/char`, appends `meson.build` entries, adds enum slots after `VIRT_MYUART` in `virt.h`, and adds memmap rows plus one block per device in `virt.c`:

```c
DeviceState *vision = qdev_new(TYPE_SoC64_VISION);
SysBusDevice *vision_sb = SYS_BUS_DEVICE(vision);
sysbus_realize_and_unref(vision_sb, &error_fatal);
sysbus_mmio_map(vision_sb, 0, virt_memmap[VIRT_SoC64_VISION].base);
```

Nothing in UART0, CLINT, PLIC, DRAM or virtio changes, so a kernel that boots on stock `virt` boots on the patched one. The custom devices get no device-tree nodes, so they are for bare-metal apps and hand-written Linux drivers, not automatic discovery.

**Figure 2: Patch-kit flow.**
```mermaid
flowchart LR
    S1["1 Copy .c/.h<br/>hw/misc, hw/char"] --> S2["2 Append meson snippet"]
    S2 --> S3["3 Add virt.h enum slots<br/>after VIRT_MYUART"]
    S3 --> S4["4 Add virt.c memmap rows<br/>and qdev_new blocks"]
    S4 --> S5["5 Rebuild QEMU"]
    S5 --> S6["6 Run smoke apps"]
    S6 --> S7["7 Boot Linux<br/>run_linux.sh"]
```

## Failure / Debug Story
The island is easy to keep in a README and hard to keep in a forked `virt.c`. Reading the vendored `qemu/hw/riscv/virt.c` against the header for this post turned up three differences:

```c
// qemu/hw/riscv/virt.c (vendored tree)
    [VIRT_MYUART] =       { 0x10000200,       0x100 },
#ifdef SOC64_SPI_x
    [VIRT_MYSPI]=         { 0x10000300,         0x100 },
    // [VIRT_SoC64_SPI]       = { 0x10000300,        0x100 },
#endif
    [VIRT_SoC64_I2C]       = { 0x10000400,        0x100 },
    [VIRT_SoC64_GPIO] =   { 0x10000500,          0x10 },
    [VIRT_SoC64_DMA]       = { 0x10000500,        0x100 },
```

1. **GPIO and DMA share `0x1000_0500`.** The GPIO model was added later at a base the DMA already owned. The DMA instantiation block is wrapped in `#if 0`, so only GPIO is live. `dma_smoke` cannot run on this tree.
2. **`soc64-spi` maps at `0x0`.** Its memmap row is commented out in favour of `VIRT_MYSPI` (the SSI master with a flash slave). The `soc64-spi` instantiation block is still active and maps at `virt_memmap[VIRT_SoC64_SPI].base`, which is zero for a missing initializer. Firmware that expects the simple SPI at `0x1000_0300` will reach the SSI master instead, with a different register layout.
3. **No AHB UART.** There is no `soc64_ahb_uart.c` in the tree, so `ahb_uart_smoke` has nothing at `0x1000_0900`.

None of these break Linux, because none of them touch virtio. They break the bare-metal apps that trust the header. That is the failure mode of a memory map kept in two places: the guest-facing header stays tidy while the machine model drifts.

**Figure 3: Header vs merged tree.**
```mermaid
flowchart LR
    subgraph HDR["soc64_virt_mmio_map.h and patch kit"]
        H3["0x300 soc64-spi"]
        H5["0x500 soc64-dma"]
        H9["0x900 soc64-ahb-uart"]
    end
    subgraph MRG["vendored qemu/hw/riscv/virt.c"]
        M3["0x300 amb-soc64-spi-master<br/>plus flash slave"]
        M0["0x000 soc64-spi<br/>row commented out"]
        M5["0x500 soc64-gpio, 0x10 bytes<br/>DMA block is #if 0"]
        M9["0x900 nothing"]
    end
    H3 -.->|"drift"| M3
    H3 -.->|"drift"| M0
    H5 -.->|"collision"| M5
    H9 -.->|"missing"| M9
```

## What Changed

| Item | Patch kit (reference) | Vendored tree today | Action |
|------|----------------------|---------------------|--------|
| SPI at `0x300` | `soc64-spi` | SSI master + flash slave; `soc64-spi` at `0x0` | give each SPI its own slot |
| `0x500` | DMA | GPIO (DMA disabled) | move GPIO to a free slot (`0x0B00` is free) and re-enable DMA |
| `0x900` | AHB UART, `loopback=true` | absent | merge the model or mark the app unsupported |
| virtio `0x1000_1000` | untouched | untouched | keep |
| DT nodes | none | none | document "bare-metal only" |

**Figure 4: Map-change gate before adding a device.**
```mermaid
flowchart TD
    N["New QEMU device"] --> A["Pick next free 0x100 slot<br/>below 0x1000_1000"]
    A --> B["Add to soc64_virt_mmio_map.h"]
    B --> C["Add enum, memmap row, qdev block"]
    C --> D{"grep memmap for the base<br/>exactly one owner?"}
    D -->|"no"| A
    D -->|"yes"| E{"every qdev block maps<br/>a base with a memmap row?"}
    E -->|"no"| C
    E -->|"yes"| F["Rebuild, run mmio_smoke,<br/>then the device's smoke app"]
    F --> G["Boot Linux once"]
```

## Repro / Checklist
```bash
# Every memmap row and its base in the vendored tree
grep -n "\[VIRT_" SoC64/QEMU/qemu/hw/riscv/virt.c | sed -n 1,40p

# Every place a device is mapped
grep -n "sysbus_mmio_map" SoC64/QEMU/qemu/hw/riscv/virt.c

# Rebuild and run the platform gate first, then a device app
cd SoC64/QEMU/qemu/build && make -j"$(nproc)"
cd ../../soc64_baremetal/mmio_smoke && make run
cd ../vision_smoke && make run

# Linux boot check
cd ../../soc64_linux/linux_boot && ./run_linux.sh
```

- One base, one owner. Grep the base across the memmap before you merge.
- Every `sysbus_mmio_map` must use a memmap entry that exists in the same build configuration.
- Keep the guest header and the machine model in one review. If only one changes, ask why.
- Never move UART0, CLINT, PLIC, DRAM or virtio. The island exists so you do not have to.
- Record the ASIC base next to the virt base so drivers can be ported by changing one constant.

## Lessons
1. In an emulator, the memory map is integration work, the same as on silicon.
2. Reserve a region and allocate slots in order. Collisions happen when someone picks "a free-looking address".
3. A missing designated initializer in a C memmap array is base 0, not an error.
4. Additive patches protect the OS boot path. They do not protect your own devices from each other.
5. Audit the merged tree against the header periodically. The header is the promise; `virt.c` is the truth.

## CTA
Print your emulator's memmap and your guest header side by side. Draw one line per device. Any device with two lines, no line, or a line to zero is your next bug report.
