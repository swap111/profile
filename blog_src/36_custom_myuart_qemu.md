# Custom MyUART at 0x10000200 on QEMU Virt: My Experiences From The Past: Sweat To Register To Reality

**Category:** Software Emulation / Peripheral Modelling · **Level:** Intermediate · **Read time:** 8 min
**Related:** [32 QEMU peripheral island](32-qemu-peripheral-island.html) · [37 MMIO smoke UART/CLINT/PLIC](37-mmio-smoke-uart-clint-plic.html) · [39 QEMU smoke-app matrix](39-qemu-smoke-app-matrix.html) · 80 QEMU virt UART hello · 75 AHB UART slot 1 bridge · 76 UART loopback

## Hook
Our custom QEMU UART comes out of reset with transmit disabled. Write a byte to `TX_DATA` before setting `CONTROL.TX_EN` and it disappears: no error, no log line, no character.
That is faithful to many real UARTs. It is also the most common way a first driver "writes into the void" on a new peripheral model.

## At a Glance
- **Problem:** QEMU `virt` has one console UART (ns16550 at `0x1000_0000`). We wanted a second, team-defined UART so drivers and the console could be tested separately, mirroring a dual-UART SoC.
- **Design:** `myuart`, a sysbus device at `0x1000_0200` with seven 32-bit registers, a 16-byte RX FIFO and a chardev backend wired to the third `-serial` option.
- **Gotchas:** `CONTROL` resets to `0x2880` (TX_EN and RX_EN clear), only 4-byte accesses are valid, and the IRQ line is declared but never wired to the PLIC.
- **Result:** the `soc64_uart` app echoes characters typed on `tcp:5556` back on MyUART and mirrors them on the console.

## Context
The device lives in the vendored tree (`qemu/hw/char/myuart.c`, `qemu/include/hw/char/myuart.h`) and is instantiated in `qemu/hw/riscv/virt.c`. The bare-metal app and a copy of the QEMU files to patch are in `SoC64/QEMU/soc64_baremetal/soc64_uart/`.

| UART | Base | Model | Backend | Role |
|------|------|-------|---------|------|
| UART0 | `0x1000_0000` | stock ns16550 | `serial_hd(0)`, `-serial mon:stdio` | console |
| (unused) | n/a | n/a | `serial_hd(1)`, `-serial null` | placeholder |
| MyUART | `0x1000_0200`, size `0x100` | `myuart` | `serial_hd(2)`, `-serial tcp::5556,server,nowait` | test channel |

**Figure 1: Two UARTs, three serial backends.**
```mermaid
flowchart LR
    subgraph HOST["Host"]
        TERM["Terminal<br/>mon:stdio"]
        NC["nc localhost 5556"]
    end
    subgraph QEMU["qemu-system-riscv64 virt"]
        S0["serial_hd(0)"] --> U0["UART0 ns16550<br/>0x1000_0000"]
        S1["serial_hd(1)<br/>null"]
        S2["serial_hd(2)"] --> MU["myuart<br/>0x1000_0200"]
        CPU["rv64 hart<br/>soc64_uart.elf"]
    end
    TERM <--> S0
    NC <--> S2
    CPU --> U0
    CPU <--> MU
```

## How It Works

| Offset | Register | Reset | Notes |
|--------|----------|-------|-------|
| `0x00` | BAUD | `0x2` | stored only |
| `0x04` | TX_DATA | `0x0` | sends `value & 0xFF` only if `CONTROL.TX_EN` and a backend is connected |
| `0x08` | RX_DATA | `0x0` | pops the 16-byte RX FIFO |
| `0x0C` | STATUS | `0x7` | bit0 TX_EMPTY, bit1 TX_FULL, bit2 RX_VALID; recomputed on every read |
| `0x10` | CONTROL | `0x2880` | bit0 TX_EN, bit1 RX_EN, both 0 at reset |
| `0x14` | STATUS_CLEAR | `0x0` | clears the written STATUS bits |
| `0x18` | INTERRUPT_EN | `0x0` | stored; no effect (IRQ not wired) |

The transmit path in the model:

```c
// qemu/hw/char/myuart.c
case MYUART_REG_TX_DATA:
    s->reg_tx_data = (uint32_t)value;
    if (s->reg_control & MYUART_CTRL_TX_EN) {
        ch = (unsigned char)(value & 0xFF);
        if (qemu_chr_fe_backend_connected(&s->chr)) {
            qemu_chr_fe_write_all(&s->chr, &ch, 1);
        }
    }
    break;
```

The receive path gives the host backpressure: `myuart_chr_can_receive` returns `16 - rx_fifo_count`, so QEMU never offers more bytes than the FIFO can hold. If `RX_EN` is clear, received bytes are dropped.

The driver's init sequence is what makes it work:

```c
// soc64_uart/drivers/myuart.c
uart->baud = 0x2;
uart->interrupt_en = 0x0;          /* pure polling */
uart->status_clear = 0x7;
uart->control = CTRL_TX_EN | CTRL_RX_EN;
```

**Figure 2: The echo loop.**
```mermaid
sequenceDiagram
    participant H as nc on tcp 5556
    participant Q as myuart model
    participant F as Firmware
    participant C as UART0 console
    F->>Q: CONTROL = TX_EN or RX_EN
    F->>Q: banner and register dump via TX_DATA
    Q->>H: banner bytes
    H->>Q: typed byte
    Q->>Q: push RX FIFO, RX_VALID on next STATUS read
    F->>Q: poll STATUS until RX_VALID
    F->>Q: read RX_DATA
    F->>Q: TX_DATA echo
    Q->>H: echoed byte
    F->>C: same byte on console
```

## Failure / Debug Story
The first version of this post said the device was not registered in the machine model, so the app wrote to nothing. The repo does not record that, and the merged `virt.c` does register it. What the code does show are four ways the same symptom, "I wrote and nothing came out", can happen on this model:

1. **TX not enabled.** `CONTROL` resets to `0x2880`. Bits 0 and 1 are clear. A `TX_DATA` write before `myuart_init` is stored and discarded.
2. **No backend on the third serial.** MyUART uses `serial_hd(2)`. Run QEMU with fewer than three `-serial` options and the chardev is not connected; TX is silently skipped.
3. **Wrong access size.** The ops table allows only 4-byte accesses. The driver uses a struct of `volatile uint32_t`, which is right. A byte store from a habit learned on the 16550 is rejected by QEMU's memory core.
4. **Waiting for an interrupt.** `sysbus_init_irq` is called, but `virt.c` never connects MyUART's IRQ to the PLIC. `INTERRUPT_EN` is stored and does nothing. The header says it plainly: "unused for polling, but reserved".

One more subtlety: STATUS resets to `0x7`, which claims TX_FULL and RX_VALID. The model recomputes STATUS at the start of every read, so firmware never sees that value. A model that returned the raw reset value would make the first `putc` spin forever on TX_FULL.

**Figure 3: Why a byte goes missing.**
```mermaid
flowchart TD
    W["Firmware writes TX_DATA"] --> A{"access size 4 bytes?"}
    A -->|"no"| X1["Rejected by QEMU memory core"]
    A -->|"yes"| B{"CONTROL.TX_EN set?"}
    B -->|"no, reset value 0x2880"| X2["Stored, not sent"]
    B -->|"yes"| C{"chardev on serial_hd(2)?"}
    C -->|"no, fewer than 3 -serial"| X3["Stored, not sent"]
    C -->|"yes"| OK["Byte appears on tcp 5556"]
    I["Firmware waits for RX IRQ"] --> X4["Never fires: IRQ not wired to PLIC"]
```

## What Changed

| Item | Original post | Repo today |
|------|---------------|------------|
| Register set | "SCR, THR, LSR" | MyUART's own map: BAUD, TX_DATA, RX_DATA, STATUS, CONTROL, STATUS_CLEAR, INTERRUPT_EN |
| App path | `apps/custom_uart_10000200` | `soc64_baremetal/soc64_uart` (README still uses the old path) |
| Failure story | device not registered | not recorded; replaced with the four verified silent-drop paths |
| Console mirror | `[UART0] RX: 0x..` hex log | hex log commented out; raw character echoed to UART0 |
| Patch copy | n/a | app's `QEMU_Files_To_Be_Modified/myuart.c` differs from the merged copy by one init `printf` |
| IRQ | not mentioned | declared, not wired |

**Figure 4: Bring-up order for any new QEMU UART model.**
```mermaid
flowchart LR
    S1["Add memmap row<br/>one owner per base"] --> S2["qdev_new, set chardev,<br/>realize, mmio_map"]
    S2 --> S3["Wire IRQ to PLIC<br/>or document polling only"]
    S3 --> S4["Check reset values<br/>TX and RX enables"]
    S4 --> S5["Driver init enables TX and RX"]
    S5 --> S6["Echo test over its own chardev"]
    S6 --> S7["Console mirror on UART0"]
```

## Repro / Checklist
From `SoC64/QEMU/soc64_baremetal/soc64_uart` (QEMU built from the vendored tree, which already contains `myuart`):

```bash
make
make run          # -serial mon:stdio -serial null -serial tcp::5556,server,nowait
# in a second terminal
nc localhost 5556
```

- Count your `-serial` options. MyUART needs the third one.
- Enable TX and RX in `CONTROL` before the first write. Check the reset value in the header, not in your memory of other UARTs.
- Use 32-bit accesses only.
- Poll `STATUS.RX_VALID`; do not wait for an interrupt until the IRQ is wired and in the device tree.
- Keep the patch copies under `QEMU_Files_To_Be_Modified/` in sync with the merged tree, or delete them.

## Lessons
1. A second UART is cheap in QEMU and pays for itself: console logging and driver traffic stop interfering.
2. Silent drops are the default behaviour of peripheral models. List every condition under which a write is ignored.
3. Reset values matter as much in a model as in RTL. `0x2880` with both enables clear is a design decision; document it.
4. Recomputing status on read hides reset-value bugs in the model. Know which one your model does.
5. "IRQ reserved" should be visible to firmware authors, not buried in a header comment.

## CTA
Pick one peripheral model in your emulator. Write down every path by which a guest write is accepted but has no visible effect. If the list has more than two entries, add a guest-error log to each one.
