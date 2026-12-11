# CI for Hardware Regressions: Azure Pipelines on Real Verilator: My Experiences From The Past: Sweat To Register To Reality

**Category:** CI/CD for Hardware / Verification Infrastructure · **Level:** Intermediate · **Read time:** 10 min
**Related:** [17 Regression summary](17-regression-summary-signal-to-noise.html) · [20 Fast-sim parameterization](20-fast-sim-parameterization-tradeoffs.html) · [23 Reproducible debug loops](23-reproducible-debug-loops.html) · 51 Verilator 5 CI gate · 132 Azure dual-job PR CI · 136 CRLF normalize on Linux agents · 139 continue-on-error CI policy

## Hook
Our first Azure pipeline for the SoC went in on 27 May 2026. The same day it needed three fixes, and none of them was about RTL: the Ubuntu 22.04 Verilator package was 4.038 and rejected `--timing`, shell scripts checked out with Windows line endings, and the RISC-V compiler was not on the PATH.
Hardware CI fails first on the toolchain. Plan for that.

## At a Glance
- **Problem:** regressions that only run on developers' Windows/MSYS2 machines drift: different tools, uncommitted files, nobody runs the full list.
- **Root cause:** a Verilator `--timing` testbench needs Verilator 5; agents, line endings and compiler paths differ from the laptop.
- **Fix:** a pipeline that provisions tools with one script, refuses anything but Verilator 5.x, normalizes line endings, runs the same `make` targets developers run, and fails on `OVERALL: FAIL` in the summaries.
- **Result:** PR runs gate on a regression, scheduled runs cover the full profile, and logs are published on every run, pass or fail.

## Context
`azure-pipelines.yml` sits at the root of the soc-platform repo. From May to September 2026 it ran the simple-core SoC64-M SoC (`asic_top`). Since 23 Sep 2026 that tree is archived and the pipeline runs only the CVA6-based SoC64-A SoC. The structure stayed the same; the targets got new names.

**Figure 1: The current pipeline.**
```mermaid
flowchart LR
    TRIG["Push or PR to master/main"] --> J1["advanced_soc_ci<br/>180 min"]
    CRON["cron 0 3 */2 * *<br/>every 2nd day"] --> J2["advanced_nightly_full_regress<br/>480 min"]
    J1 --> A1["CRLF to LF on soc/scripts/*.sh"]
    A1 --> A2["provision_ci_tools.sh --verilator<br/>fail unless Verilator 5.x"]
    A2 --> A3["make compile<br/>SOC64_MINIMAL_SOC=1"]
    A3 --> A4["make mini-regress<br/>SIM_PLUSARGS=+NO_VCD"]
    A4 --> A5["grep OVERALL: FAIL<br/>error if no summary"]
    A5 --> A6["Publish soc/artifacts"]
    J2 --> B3["make compile<br/>SOC64_MINIMAL_SOC=0 XAI_VISION=1"]
    B3 --> B4["make full-regress"]
    B4 --> B5["both full summaries required"]
    B5 --> B6["Publish nightly logs"]
```

## How It Works
Every job follows the same five steps. The tool step is the one that saved us the most time:

```yaml
- bash: |
    set -euo pipefail
    "$(SOC_ROOT)/soc/scripts/provision_ci_tools.sh" --verilator
    verilator --version 2>&1 | grep -qE 'Verilator 5\.' || {
      echo "##[error]Verilator 5.x required (Makefile uses --timing). Use ubuntu-24.04 or newer."
      exit 1
    }
```

`provision_ci_tools.sh` installs `make g++ python3 curl ca-certificates` plus `verilator gcc-riscv64-unknown-elf` from apt, with optional `--coverage` (lcov) and `--oss-backend` (yosys, opensta) profiles, and prints the tool versions. The pool comment records why the image matters: "jammy apt ships 4.038; noble ships 5.020".

The gate step reads the summaries written by `regress_summary.py`:

```bash
for f in artifacts/*_regress_summary.txt; do
  cat "$f"
  if grep -q 'OVERALL: FAIL' "$f"; then fail=1; fi
done
if [ ! -f artifacts/directed_mini_regress_summary.txt ] && [ ! -f artifacts/cpu_mini_regress_summary.txt ]; then
  echo "##[error]No mini-regress summary files under soc/artifacts/"; exit 1
fi
exit $fail
```

| Step | Simple-core era (May-Sep 2026) | Current |
|------|-------------------------------|---------|
| Agent | `ubuntu-24.04` (after day 1) | `ubuntu-24.04` |
| Tools | apt Verilator + apt RISC-V GCC via `provision_ci_tools.sh` | same script under `soc/scripts/` |
| PR build | `make compile` in `ASIC_RTL/` | `make compile SOC64_MINIMAL_SOC=1` in `soc/` |
| PR regress | `directed-regress` (continue on error) + full `cpu-regress` (always runs) | `mini-regress` |
| Scheduled | full `cpu-regress`, daily 02:00 | `full-regress`, `XAI_VISION=1`, every 2nd day 03:00 |
| Gate | `grep 'OVERALL: FAIL'` | same, plus "summary missing" is an error |
| Extras | optional coverage job, optional completion webhook | `EMAIL_NOTIFY_WEBHOOK_URL` variable kept, empty |

**Figure 2: One PR job, step by step.**
```mermaid
sequenceDiagram
    participant AZ as Azure agent ubuntu-24.04
    participant SH as provision_ci_tools.sh
    participant MK as soc Makefile
    participant PY as regress_summary.py
    participant ART as Pipeline artifact
    AZ->>AZ: checkout, depth 1
    AZ->>AZ: sed CRLF to LF on scripts
    AZ->>SH: install verilator and riscv64 gcc from apt
    SH-->>AZ: versions printed
    AZ->>AZ: fail unless Verilator 5.x
    AZ->>MK: make compile, then make mini-regress
    MK->>PY: write directed and cpu summaries
    AZ->>AZ: grep OVERALL FAIL, check files exist
    AZ->>ART: publish soc/artifacts even on failure
```

## Failure / Debug Story
The commit history of `azure-pipelines.yml` is a short course in hardware CI.

- **27 May, first version:** `ubuntu-22.04`, Verilator from apt, the xPack RISC-V GCC downloaded from GitHub, `directed-regress` + `cpu-regress-fast` on PRs, full `cpu-regress` nightly.
- **27 May, two fixes later:** the compiler PATH for the install and build steps, then "Verilator 5 on ubuntu-24.04 and LF shell scripts". The commit message: "jammy ships Verilator 4.038 which rejects --timing; noble has 5.020. Normalize CRLF scripts for Linux bash and enforce Verilator 5.x at install." A `.gitattributes` came in the same commit.
- **28 May:** apt `gcc-riscv64-unknown-elf` replaced the xPack download. The directed step got `continueOnError` and the CPU step `condition: always()`, so a directed failure no longer hid the CPU results. PR CI switched from `cpu-regress-fast` to the full `cpu-regress`. An optional completion webhook posted `cpuOverall`/`directedOverall` parsed from the summaries. An optional coverage job appeared and, the same day, learned to write `status=NO_DAT_FILES` or `status=EMPTY_INFO` instead of failing when Verilator produced no coverage data.
- **29 May:** the install commands moved into the shared `provision_ci_tools.sh`.
- **17 Jun:** CI jobs for the CVA6-based SoC were added.
- **23 Sep:** the simple-core tree was archived "so Advanced has no CI or tool dependency".

**Figure 3: Day-one failures and their guards.**
```mermaid
flowchart TD
    F1["Verilator 4.038 on jammy<br/>rejects --timing"] --> G1["ubuntu-24.04 plus<br/>grep for Verilator 5. at install"]
    F2["CRLF in .sh from Windows checkout<br/>bash fails on Linux"] --> G2["sed CRLF to LF step<br/>plus .gitattributes"]
    F3["RISC-V GCC not on PATH"] --> G3["apt gcc-riscv64-unknown-elf<br/>in provision script"]
    F4["Directed failure stopped the job<br/>before CPU tests"] --> G4["continueOnError on directed,<br/>always() on CPU and gate"]
    F5["Coverage job with no .dat files"] --> G5["status=NO_DAT_FILES artifact,<br/>job stays non-blocking"]
```

## What Changed

| Without CI | With CI |
|-----------|---------|
| Regressions run when someone remembers | Every push and PR to master/main |
| Tool version = whatever is on the laptop | Verilator 5.x enforced; versions printed in every run |
| Windows line endings break Linux runs | Normalized in the pipeline and by `.gitattributes` |
| Results in a local terminal | Logs and summaries published as pipeline artifacts on every outcome |
| "Fast" subset in the gate | Full CPU list in the PR gate from 28 May; full profile on a schedule |

Not in the pipeline file today: FPGA bitstream builds, hardware-in-the-loop runs over JTAG, and waveform dumps (`SIM_PLUSARGS` is `+NO_VCD`).

**Figure 4: Which run answers which question.**
```mermaid
flowchart LR
    PR["PR job<br/>minimal profile, mini-regress"] --> Q1["Did this change break<br/>the core SoC paths?"]
    NIGHT["Scheduled job<br/>full profile, XAI_VISION=1"] --> Q2["Does the whole product<br/>configuration still pass?"]
    LOCAL["Developer machine<br/>same make targets"] --> Q3["Why did it fail?<br/>REPRODUCE plus waveform"]
    ART["Published artifacts"] --> Q3
```

## Repro / Checklist
Reproduce a CI run locally on Ubuntu 24.04 (current tree):

```bash
cd SoC64/Advanced_RISCV_System/soc
find scripts -name '*.sh' -exec sed -i 's/\r$//' {} +
scripts/provision_ci_tools.sh --verilator
verilator --version
make clean-ver
make compile SOC64_MINIMAL_SOC=1 SIMULATOR=VERILATOR
make mini-regress SIMULATOR=VERILATOR SIM_PLUSARGS="+NO_VCD"
grep -H 'OVERALL' artifacts/*_mini_regress_summary.txt
```

- Gate on the summary line and on the existence of every expected summary file.
- Fail at install time on the wrong major tool version; do not wait for elaboration errors.
- Normalize line endings in CI even if `.gitattributes` exists; checkouts vary.
- Let later steps run after an earlier regression fails, and publish artifacts with `condition: always()`.
- Keep CI on the same `make` targets developers use. No CI-only simulation scripts.
- Record the local Verilator version next to the CI one. Our archived logs show 5.050 locally while CI takes whatever 5.x noble's apt provides.

## Lessons
1. Hardware CI breaks on tools before it breaks on RTL. Check versions at install and print them in every run.
2. The gate is only as good as its parser. Fail on `OVERALL: FAIL` and on missing summaries.
3. A failing first step should not hide later evidence. Run the CPU regression even when directed fails, and always publish logs.
4. Optional jobs need a degraded state ("no coverage data") rather than a red X, or people learn to ignore them.
5. Split by cost: a minimal profile on every PR, the full product configuration on a schedule.

## CTA
If your hardware CI only runs lint, add one directed test and one CPU firmware test this week, gate on a parsed summary line, and publish the logs on failure.
