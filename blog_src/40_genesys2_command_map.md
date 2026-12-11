# Genesys 2 Bring-Up Command Map: My Experiences From The Past: Sweat To Register To Reality

**Category:** FPGA Emulation · **Level:** Intermediate · **Read time:** 7 min
**Related:** 43 ROM vs RAM boot · 44 prep-bootrom staging · 45 uart vs led bitstream · 46 XSIM fpga_top · 47 Verilator FPGA sanity · [41 BSCANE2 JTAG to AXI](41-bscane2-jtag-axi.html) · 48 CVA6 bitstream-test

## Hook
New engineers kept asking for one table: compile, synthesize, bitstream, program. The answers were spread across a top README, an RTL README, a JTAG guide and two firmware READMEs.
The fix was not a new tool. It was a single command map, backed by a Makefile that refuses to build a bitstream from the wrong ROM image.

## At a Glance
- **Problem:** Genesys 2 bring-up of the SoC64 Simple RISC-V SoC needed six-plus commands in the right order, and the order mattered because the firmware is baked into the bitstream.
- **Root cause:** The boot ROM contents come from a `bootrom.hex` file that Vivado reads at synthesis time. Skip or misorder the staging step and you get a perfectly routed bitstream that runs the wrong program, or nothing.
- **Fix:** `FPGA_README.md` carries one "Quick command map" table. The Makefile holds the part (`PART ?= xc7k325tffg900-2`) in a single variable, passes it to both synth and impl, and guards the ROM image at three points.
- **Result:** One documented bring-up order: Verilator sanity, then XSIM full-top sim, then synth and implement, then program and press reset.

## Context
The board is a Digilent Genesys 2 (`xc7k325tffg900-2`). The FPGA top `fpga_top.v` wraps the same `asic_top` that the ASIC simulation uses. All SoC RTL stays under `ASIC_RTL/src/` and is compiled into the FPGA build by the FPGA Makefile, not copied.

**Figure 1: Where the Genesys 2 flow lives in the Simple RISC-V tree.**
```mermaid
flowchart LR
  subgraph FW["software/testcases"]
    LED["genesys2_gpio_led<br/>ROM image"]
    UH["genesys2_uart_hello<br/>ROM image"]
    RAMT["simple_core_cpu_tests<br/>RUN_FROM_RAM=1"]
  end
  subgraph FR["FPGA_RTL"]
    MK["Makefile<br/>PART, targets"]
    TOPV["fpga_top.v"]
    BSC["src/bscan_axi_dbg.sv"]
    TCL["xilinx/build_genesys2.tcl"]
    XDC["constraints/genesys2_gpio_led.xdc"]
    WK["work_fpga/<br/>bootrom.hex, fpga_top.bit"]
  end
  subgraph AR["ASIC_RTL"]
    ASIC["asic_top.v + src/*.sv<br/>shared with ASIC sim"]
  end
  subgraph FS["FPGA_Simulation"]
    XS["simulate-xsim<br/>full fpga_top"]
    VS["sanity-verilator<br/>gpio + uart bench"]
  end
  LED --> MK
  UH --> MK
  MK --> WK
  MK --> TCL
  TOPV --> TCL
  BSC --> TCL
  ASIC --> TCL
  XDC --> TCL
  TCL --> WK
  WK --> XS
  RAMT -.->|"OpenOCD bscan_load"| WK
```

## How It Works
The command map from `FPGA_README.md`, run from `Simple_RISCV_System/`:

| Step | Command | Output |
|------|---------|--------|
| Compile (XSIM elaboration check) | `make -C FPGA_RTL compile` | `FPGA_RTL/work_fpga/` |
| Synthesize | `make -C FPGA_RTL synthesize` | synth checkpoint and reports |
| Implement + bitstream | `make -C FPGA_RTL implement` | `FPGA_RTL/work_fpga/fpga_top.bit` |
| Bitstream alias | `make -C FPGA_RTL bitstream` | same as `implement` |
| XSIM full-top sim | `make -C FPGA_Simulation simulate-xsim` | log and VCD under `FPGA_Simulation/artifacts/xsim/` |
| Verilator sanity | `make -C FPGA_Simulation sanity-verilator-lint`, then `sanity-verilator` | `FPGA_Simulation/artifacts/verilator/` |

`make -C FPGA_RTL help` prints every target and variable. The one-shot targets are `led-bitstream` and `uart-bitstream`.

The key Makefile variables:

| Variable | Default | Why it matters |
|----------|---------|----------------|
| `PART` | `xc7k325tffg900-2` | Defined once, passed as a Tcl argument to both `synth` and `impl` runs |
| `TOP` | `fpga_top` | Bitstream name follows it: `work_fpga/fpga_top.bit` |
| `USE_AXI_SRAM_LEGACY` | `1` | 6 KiB `axi_sram` on AXI slot 3 for the stack of the LED demo |
| `AXI_SRAM_SIZE_KB` | `6` | Must match the `genesys2_gpio_led` linker RAM length |
| `BAREMETAL_DIR` | `../software/testcases/genesys2_gpio_led` | Default ROM image source |
| `XDC_FILE` | `constraints/genesys2_gpio_led.xdc` | Clock, reset, UART, LEDs, PMOD JTAG pins |

Both synthesis and implementation go through the same Tcl script with the same argument list:

```makefile
$(VIVADO) -mode $(VIVADO_MODE) -source $(abspath $(VIVADO_SCRIPT)) \
    -tclargs impl $(abspath $(WORK_DIR)) $(PART) $(TOP) \
    "$(SOURCES_ABS)" "$(INCLUDE_DIRS_ABS)" "$(abspath $(XDC_FILE))" "$(SOC_VIVADO_DEFINES)"
```

**Figure 2: What build_genesys2.tcl does with those arguments.**
```mermaid
sequenceDiagram
  participant M as FPGA_RTL Makefile
  participant V as Vivado batch
  participant W as work_fpga
  M->>V: tclargs mode, work_dir, PART, TOP, sources, xdc, defines
  V->>V: create_project -in_memory -part PART
  V->>V: read_verilog -sv for every source
  V->>W: check bootrom.hex exists
  alt bootrom.hex missing
    V-->>M: ERROR run make prep-bootrom, exit 1
  else bootrom.hex present
    V->>V: define BOOTROM_HEX_FILE as absolute path
    V->>V: read_xdc, synth_design
    V->>W: fpga_top_synth.dcp and synth reports
    opt mode is impl
      V->>V: opt_design, place_design, phys_opt_design, route_design
      V->>W: fpga_top_impl.dcp, impl reports, fpga_top.bit
    end
  end
```

## Failure / Debug Story
The expensive failures in this flow were never Vivado errors. They were clean bitstreams that ran the wrong thing. The troubleshooting table in the LED demo README lists exactly those cases, and every one of them used to cost a full synth and place run to find:

- A stale `bootrom.hex`: the board runs the previous firmware.
- A RAM size mismatch: the firmware stack sits at `0x8000_1800` (6 KiB above `0x8000_0000`), so a build without the 6 KiB `axi_sram` leaves the stack pointing at nothing.
- Vivado did not load the ROM: if `rom[0]` stays zero, the core never leaves its start-up loop.
- The SoC is still held in reset: the CPU reset button was not pressed, or the PMOD JTAG reset gate was on.

The command map turned these from tribal knowledge into a decision tree.

**Figure 3: "Bitstream built, LEDs dark" triage, from the demo README.**
```mermaid
flowchart TD
  A["Bitstream programmed,<br/>LEDs dark after CPU reset"] --> B{"Synth log shows<br/>INFO BOOTROM_HEX_FILE<br/>= work_fpga/bootrom.hex?"}
  B -- No --> B1["Vivado did not load the ROM<br/>run make prep-bootrom, re-implement"]
  B -- Yes --> C{"implement printed<br/>line1 8001011380002137?"}
  C -- No --> C1["Not a genesys2 ROM image<br/>rebuild firmware, re-stage"]
  C -- Yes --> D{"USE_AXI_SRAM_LEGACY=1<br/>AXI_SRAM_SIZE_KB=6?"}
  D -- No --> D1["Stack has no RAM behind it<br/>restore Makefile defaults"]
  D -- Yes --> E{"Center CPU reset pressed,<br/>RAM_BOOT_WAIT_FOR_JTAG=0?"}
  E -- No --> E1["SoC held in reset<br/>release reset or the JTAG gate"]
  E -- Yes --> F["Check gpio.sv was not trimmed<br/>and the .bit is from this tree"]
```

## What Changed

| Before | After |
|--------|-------|
| Commands spread over several READMEs | One "Quick command map" table in `FPGA_README.md` |
| Firmware order learned by trial | Documented bring-up order, simulation first |
| Part number repeated by hand | `PART ?= xc7k325tffg900-2` once, passed to synth and impl |
| Missing ROM hex found on the bench | `build_genesys2.tcl` exits with "run: make prep-bootrom" |
| "Which ROM is in this bitstream?" | `implement` prints the staged hex line 1, `work_fpga/.bootrom_source` names the source directory |
| LED vs UART demos built by hand | `make led-bitstream` and `make uart-bitstream` one-shots |

**Figure 4: The documented bring-up order, cheapest check first.**
```mermaid
flowchart LR
  S1["1. sanity-verilator-lint<br/>gpio + uart bench"] --> S2["2. simulate-xsim<br/>full fpga_top, LED ROM"]
  S2 --> S3["3. synthesize + implement<br/>work_fpga/fpga_top.bit"]
  S3 --> S4["4. Program via Hardware Manager<br/>press center CPU reset"]
  S4 --> S5{"Observable?"}
  S5 -- "LED walk on led[7:0]" --> OK["ROM boot done"]
  S5 -- "Optional" --> S6["5. RAM boot: uart_gpio_ram<br/>OpenOCD BSCAN load"]
```

**Figure 5: Make target dependencies behind the table.**
```mermaid
flowchart TD
  LB["led-bitstream"] --> PB["prep-bootrom"]
  LB --> IO["implement-only"]
  UB["uart-bitstream"] --> PBU["prep-bootrom-uart"]
  UB --> IO
  PBU --> PB
  IMP["implement"] --> HEX{"work_fpga/bootrom.hex<br/>exists?"}
  HEX -- No --> PB
  HEX -- Yes --> IO
  BS["bitstream"] --> IMP
  LD["led-demo"] --> PB
  LD --> CMP["compile, XSIM xvlog"]
  IO --> BIT["vivado impl<br/>fpga_top.bit"]
```

## Repro / Checklist
From `SoC64/Archive/Simple_RISCV_System/` (the Simple RISC-V tree is archived; the CVA6 product tree has its own flow, see article 48):

```bash
make -C FPGA_Simulation sanity-verilator-lint
make -C FPGA_Simulation simulate-xsim          # expect [TB][RESULT] PASS
make -C FPGA_RTL led-bitstream                  # LED ROM + implement in one shot
# or: make -C FPGA_RTL prep-bootrom && make -C FPGA_RTL implement
make -C FPGA_RTL help                           # every target and variable
```

- Confirm the synth log prints `INFO: BOOTROM_HEX_FILE = .../work_fpga/bootrom.hex`.
- Confirm `implement` printed `bitstream uses staged bootrom line1: 8001011380002137`.
- Check `work_fpga/.bootrom_source` names the firmware directory you meant.
- Check the timestamp of `work_fpga/fpga_top.bit` before you program.
- Program through Vivado Hardware Manager on the USB JTAG port, then press the center CPU reset button.
- Serial terminal, if used: 115200 8N1 on the USB-UART port.

## Lessons
1. When firmware is baked into the bitstream, the build order is part of the design. Write it down as a table, not prose.
2. Keep the part number in one variable and pass it to every Vivado step. Repeated literals drift.
3. Fail early on missing inputs. A Tcl check for `bootrom.hex` costs one line and saves a full synthesis run.
4. Print what went in. One line of the staged hex in the `implement` output answers "which ROM is this?" without opening Vivado.
5. Put the cheap checks first: Verilator sanity in minutes, XSIM before bitgen, the bench last.

## CTA
If your FPGA bring-up needs a senior engineer in the room, write the command map. Which step in your flow fails silently today?
