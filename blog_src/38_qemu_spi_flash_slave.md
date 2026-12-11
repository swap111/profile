# SoC64 SPI Master and Flash Slave in QEMU: My Experiences From The Past: Sweat To Register To Reality

**Category:** Software Emulation / Peripheral Modelling · **Level:** Advanced · **Read time:** 9 min
**Related:** [32 QEMU peripheral island](32-qemu-peripheral-island.html) · [36 Custom MyUART on QEMU](36-custom-myuart-qemu.html) · [39 QEMU smoke-app matrix](39-qemu-smoke-app-matrix.html) · [37 MMIO smoke](37-mmio-smoke-uart-clint-plic.html) · [40 Genesys2 command map](40-genesys2-command-map.html)

## Hook
Our QEMU flash model answers the JEDEC ID command on the same byte that carries the command. A real SPI NOR answers on the bytes after it.
The driver we wrote against the model reads the ID one byte early. It works perfectly in QEMU. On a real part it would print one idle byte first and lose the last ID byte. The emulator caught a lot. It also taught the driver a habit the hardware will punish.

## At a Glance
- **Problem:** exercise SPI NOR flash flows (JEDEC ID, write enable, page program, read, sector erase, chip erase) in firmware before a board exists.
- **Design:** an MMIO SPI master (`amb-soc64-spi-master`) at `0x1000_0300` that owns a QEMU SSI bus, with a flash slave (`amb-soc64-flashslave`) attached to that bus inside `virt.c`. Chip erase needs an `A`,`M`,`B` unlock prefix.
- **Fidelity gaps:** ID returned on the opcode byte; CS does not gate traffic; page program overwrites instead of clearing bits; chip erase fills `0x00`; a data byte of `0x9F` is decoded as a JEDEC command. There is no clock-mode (CPOL/CPHA) model at all.
- **Result:** `soc64_spi` runs JEDEC read, chip erase, 100-byte page program, read-back and sector erase, and prints the pages. It prints; it does not compare.

## Context
The models are in the vendored QEMU tree under `hw/ssi/` and are enabled in `virt.c` by `#define SOC64_SPI_x 1`. The app is `SoC64/QEMU/soc64_baremetal/soc64_spi/` (its header names it `test_custom_spi_flash.c`).

**Figure 1: Where the flash sits.**
```mermaid
flowchart LR
    CPU["rv64 hart<br/>soc64_spi.elf"] -->|"MMIO 0x1000_0300"| M["amb-soc64-spi-master<br/>CTRL, STATUS, TXDATA, RXDATA, CS"]
    M -->|"ssi_transfer per TXDATA write"| BUS["QEMU SSI bus 'spi'"]
    M -->|"CS write calls set_cs"| F
    BUS --> F["amb-soc64-flashslave<br/>8 MB, 256 B page, 4 KB sector"]
    CPU --> U["UART0 console<br/>0x1000_0000"]
```

## How It Works
The master is byte-oriented. A write to `TXDATA` performs one full-duplex SSI transfer and latches the returned byte in `RXDATA`:

```c
// qemu/hw/ssi/amb_soc64_spi_master.c
case SPI_TXDATA:
    s->txdata = value;
    s->rxdata = ssi_transfer(s->bus, (uint8_t)value);
    s->status = SPI_TX_DONE;
    break;
case SPI_CS:
    s->cs = value;
    ... sp->spc->set_cs(sp, value ? true : false);
```

| Offset | Register | Behaviour |
|--------|----------|-----------|
| `0x00` | CTRL | stored only (driver writes `0x1`) |
| `0x04` | STATUS | `TX_DONE` (bit 0 in the `.c`) after each transfer |
| `0x08` | TXDATA | write = one SSI byte transfer |
| `0x0C` | RXDATA | last returned byte; reading does not clock the bus |
| `0x10` | CS | non-zero selects; zero deselects and resets the slave's command state |

The flash slave decodes one byte at a time:

| Opcode | Command | Model behaviour |
|--------|---------|-----------------|
| `0x9F` | JEDEC ID | returns `0xEF` on the opcode byte, then `0x40`, `0x18` |
| `0x06` | WREN | sets status bit 1 |
| `0x05` | RDSR | returns status |
| `0x02` | Page program | 3 address bytes, then data; WEL clears at the 256-byte page boundary or on CS release |
| `0x03` | Read | 3 address bytes, then data |
| `0x20` | Sector erase | 3 address bytes; 4 KB filled with `0xFF` |
| `0x41 0x4D 0x42 0xC7` | `A`,`M`,`B` then chip erase | needs WREN; 8 MB filled with `0x00` |

The flash array is preloaded with `i & 0xFF` at realize, so a read before any program returns a counting pattern rather than zeros.

**Figure 2: The command decoder.**
```mermaid
stateDiagram-v2
    state "Idle cmd 0" as IDLE
    state "JEDEC bytes" as JED
    state "Addr x3" as ADDR
    state "Read data" as RD
    state "Program data" as PP
    state "Unlock A" as UA
    state "Unlock AM" as UAM
    state "Unlock AMB" as UAMB
    [*] --> IDLE
    IDLE --> JED: 0x9F returns EF
    JED --> IDLE: after 40 and 18
    IDLE --> ADDR: 0x03 or 0x02 or 0x20
    ADDR --> RD: cmd 03 after 3 bytes
    ADDR --> PP: cmd 02 after 3 bytes
    ADDR --> IDLE: cmd 20 erases sector
    PP --> IDLE: page wrap or CS release
    IDLE --> UA: 0x41
    UA --> UAM: 0x4D
    UAM --> UAMB: 0x42
    UAMB --> IDLE: 0xC7 with WREN erases chip
```

## Failure / Debug Story
The first version of this post blamed a CPOL/CPHA mismatch for a first byte of `0xFF`. This model cannot produce that. QEMU's SSI layer moves whole bytes; there is no clock, no phase and no polarity to get wrong. What it can produce is a byte-alignment habit.

The driver reads the ID like this:

```c
// soc64_spi/main.c
spi_select_slave();
spi_send_byte(0x9F);
id1 = spi_read_byte();      /* model already returned 0xEF here */
spi_send_byte(0x00);
id2 = spi_read_byte();
spi_send_byte(0x00);
id3 = spi_read_byte();
spi_deselect_slave();
```

On the model this prints `EF 40 18`. On a real SPI NOR, the byte clocked back during the opcode is not data; the ID arrives on the next three bytes. The same driver on hardware would print one idle byte (with a pulled-up MISO, typically `0xFF`) followed by `EF 40`, and never read the third ID byte. The original `0xFF` story points at a real risk; the cause is byte timing in the model, not clock mode.

Reading the decoder for this post turned up more gaps worth knowing before trusting a green run:

1. **CS does not gate traffic.** The slave registers `cs_polarity = SSI_CS_NONE`, so it decodes every byte, selected or not. Deselect only resets its command state.
2. **JEDEC is checked first.** `if (tx == 0x9F)` runs before any command-state check. A data byte of `0x9F` in the middle of a page program aborts the program and starts a JEDEC reply. The app's test pattern is `1..100`, which never contains `0x9F`.
3. **Program overwrites.** Real NOR programming can only clear bits, so programming over `0x00` leaves `0x00`. The model assigns the byte. Here chip erase fills `0x00` and the next page program "succeeds", which real flash would not allow.
4. **Size and ID disagree.** `FLASH_SIZE` is 8 MB; capacity code `0x18` in the ID means 16 MB.
5. **Status bits disagree.** The header defines `SPI_TX_DONE (1 << 1)` and `SPI_BUSY (1 << 2)`; the `.c` redefines them as bits 0 and 1.

**Figure 3: Same driver, model vs real NOR.**
```mermaid
sequenceDiagram
    participant D as Driver
    participant Q as QEMU flash model
    participant R as Real SPI NOR
    D->>Q: TX 0x9F
    Q-->>D: RX 0xEF (ID byte 1 already)
    D->>Q: TX 0x00
    Q-->>D: RX 0x40
    D->>Q: TX 0x00
    Q-->>D: RX 0x18
    Note over D,Q: prints EF 40 18
    D->>R: TX 0x9F
    R-->>D: RX idle byte, often 0xFF
    D->>R: TX 0x00
    R-->>D: RX 0xEF
    D->>R: TX 0x00
    R-->>D: RX 0x40
    Note over D,R: prints FF EF 40, third ID byte never read
```

## What Changed

| Item | Original post | Repo today |
|------|---------------|------------|
| Failure cause | CPOL/CPHA mismatch | no clock mode in the model; byte-alignment of the ID reply is the real risk |
| App name | `test_custom_spi_flash` | directory `soc64_baremetal/soc64_spi`, file header still says `test_custom_spi_flash.c` |
| Checks | "JEDEC ID read as first test" | JEDEC, chip erase, program, read, sector erase; output printed, not compared |
| Matrix | "in matrix with I2C, DMA apps" | separate from `spi_smoke`, which targets a different SPI model with a different register map |
| QEMU CPU | not stated | `-cpu rv64` (no vector) in this app's Makefile |

**Figure 4: Making the model safer to learn from.**
```mermaid
flowchart TD
    A["Shift JEDEC reply by one byte<br/>opcode byte returns dummy"] --> B["Gate decode on CS<br/>use an active-low CS polarity"]
    B --> C["Decode opcodes only in idle state<br/>data byte 0x9F stays data"]
    C --> D["Program as AND<br/>erase fills 0xFF"]
    D --> E["Match FLASH_SIZE to the ID capacity code"]
    E --> F["App compares read-back to tx_page<br/>prints PASS or FAIL"]
    F --> G["Same driver runs on model and board"]
```

## Repro / Checklist
From `SoC64/QEMU/soc64_baremetal/soc64_spi` (QEMU built from the vendored tree with `SOC64_SPI_x` defined):

```bash
make
make run      # qemu-system-riscv64 -machine virt -cpu rv64 -m 128M -nographic -bios none -kernel ...
```

- Read the JEDEC ID first, and check it against the device's datasheet byte order, not only the model's output.
- Write the driver to the datasheet timing: send the opcode, discard the reply, then clock out the ID.
- Include `0x9F`, `0x06` and `0xFF` in program test patterns. Data that looks like opcodes finds decoder bugs.
- After chip erase, expect `0xFF`. If you see `0x00`, the model is not NOR-faithful.
- Compare read-back with the written buffer in code and print one verdict line.

## Lessons
1. An SSI-level model cannot test clock mode. Do not credit it with catching CPOL/CPHA bugs.
2. Model the reply timing of a command exactly. Drivers learn whatever the model teaches.
3. Opcodes must only be decoded when the device is idle. Otherwise data can impersonate commands.
4. NOR program and erase semantics (AND to clear, erase to `0xFF`) are part of the interface, not detail.
5. A test that prints pages is a demo. A test that compares them is a smoke.

## CTA
If you have an emulator model for a flash, sensor or radio, run your driver's first command against the datasheet's timing diagram, byte by byte. If the model answers earlier than the part would, fix the model before the driver learns the shortcut.
