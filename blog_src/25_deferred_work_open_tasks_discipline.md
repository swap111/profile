# Deferred Work Discipline: OPEN_TASKS as Single Source of Truth: My Experiences From The Past: Sweat To Register To Reality

**Category:** Engineering Process / Bring-up Management · **Level:** Intermediate · **Read time:** 8 min
**Related:** [10 ucode_loaded vs real ucode](10-ucode-loaded-vs-real-ucode.html) · [18 Status register truthiness](18-status-register-truthiness.html) · [21 CSR smoke to E2E golden](21-csr-smoke-to-e2e-golden.html) · [26 Observability CSR design](26-observability-csr-design.html) · 148 Changelog May-Jun 2026 · 149 OPEN_TASKS deferred discipline

## Hook
Our AI engine has a status bit called `ucode_loaded` that sets after a counter reaches 8. There is no microcode loader behind it.
That is fine, because one file says so in plain words: "full FCN/ANN/CNN inference with ucode hex still queued". A placeholder is only dangerous when nobody wrote down that it is one.

## At a Glance
- **Problem:** bring-up creates shortcuts on purpose: a stub status bit, a behavioural DRAM, a CSR-only test. Each one is safe only while people remember it is a shortcut.
- **Root cause:** deferred work lived in code comments, chat threads and people's heads, with no order and no exit criteria.
- **Fix:** one `OPEN_TASKS.md` per tree, declared "the single source of truth for pending work", with phases, binary exit criteria, a "Queued (record only — not scheduled)" section, and finished items struck through rather than deleted.
- **Result:** the pattern spread to the compiler and QEMU trees, and for the product SoC it grew into a generated tracker: 204 items, each with a "Repo evidence" column.

## Context
`OPEN_TASKS.md` lives at the root of the simple-core SoC64-M tree (archived 23 Sep 2026). Its first line: "This file is the single source of truth for pending work in `Simple_RISCV_System`." The same pattern appears in `SoC64/QEMU/OPEN_TASKS.md` and in the CVA6 tree's `compiler/OPEN_TASKS.md`, which says it "tracks phases for `compiler/` the same way the top-level `OPEN_TASKS.md` tracks SoC bring-up".

**Figure 1: Where deferred work is recorded.**
```mermaid
flowchart LR
    subgraph EDGEM["SoC64-M tree (archived)"]
        OT1["OPEN_TASKS.md<br/>phases, queued, done"]
    end
    subgraph TOOLS["Other trees"]
        OT2["QEMU/OPEN_TASKS.md<br/>Priority 0-3 checklists"]
        OT3["compiler/OPEN_TASKS.md<br/>Phase 1 done, Phase 2..."]
    end
    subgraph EDGEA["SoC64-A product SoC"]
        LOGS["soc/artifacts/*.log"] --> GEN["docs/tools/status_page<br/>generator"]
        WB["Plan workbook"] --> GEN
        GEN --> CSV["docs/engineering_tracker.csv<br/>with Repo evidence column"]
        GEN --> RD["Root README.md<br/>generated, not hand-edited"]
    end
    OT1 -->|"same pattern"| OT2
    OT1 -->|"same pattern"| OT3
    OT1 -->|"grew into"| GEN
```

## How It Works
The file has a fixed shape.

**Phases with exit criteria.** "Execution order: Genesys2 demo → xAI product → ASIC signoff. Do not start the next phase until regressions for the current phase are stable."

| Phase | Goal (quoted) | Exit criteria (quoted) |
|-------|---------------|------------------------|
| 1 Genesys2 demo | Repeatable board demo: program bitstream, BSCAN RAM load, UART + GPIO + DRAM init | "Three cold boots; UART banner + GPIO `0xA5` marker without re-synth." |
| 2 xAI product | "Vision → AI data path on FPGA/prototype, not CSR-only tests." | "Named demo (frame in → score/result on UART), reproducible from a release tag." |
| 3 ASIC signoff | Tapeout-ready RTL + verification closure | "Frozen tag; regress summaries PASS; signoff waivers documented." |

Each phase has a task table with a status column (`Pending`, `Partial`, `In progress`, `Planned`, `Done`).

**Queued, explicitly unscheduled.** A section titled "Queued (record only — not scheduled)" holds work that is known and deliberately deferred:

- full FCN/ANN/CNN inference with microcode hex;
- an AI engine microcode/mode contract: a versioned microcode ISA with a load/validate flow, documented `cfg_mode` bitfields, observability CSRs (`ucode_version`, `ucode_crc_ok`, `ucode_pc`, `last_opcode`, `err_code`) and illegal-mode tests;
- 128-bit AXI, with a stated first step (a 64→128 upsizer on the DRAM path only) and "Not required for current regressions";
- a dual-core (2-hart) SoC, with a rule for when to add it: "only after a defined software split ... Do **not** add for speculative '2× speed'".

**Done stays visible.** Finished items are struck through in place, for example "~~Add a regression summary step~~ Done: `scripts/regress_summary.py` + `make regress-summary-cpu` / `make regress-summary-directed`" and "~~Add Azure Pipelines CI~~ Done".

**Figure 2: Life of an item.**
```mermaid
stateDiagram-v2
    state "Found during bring-up" as FOUND
    state "Queued, not scheduled" as QUEUED
    state "Phase task, Pending" as PENDING
    state "In progress or Partial" as WIP
    state "Struck through, Done" as DONE
    [*] --> FOUND
    FOUND --> QUEUED: known, deliberately deferred
    FOUND --> PENDING: needed for the current phase
    QUEUED --> PENDING: phase reached
    PENDING --> WIP
    WIP --> DONE: evidence named, e.g. a make target
    DONE --> [*]
```

## Failure / Debug Story
Three places where a shortcut met the file:

1. **The stub status bit.** In the behavioural AI engine, `ucode_loaded` is a 4-bit counter reaching 8 after enable. Two SoC tests check it and pass on an engine with no microcode (article 18). The file does not pretend otherwise: real inference with microcode is "still queued", and the observability CSRs that would make microcode state visible are listed as deferred.
2. **The demo scope.** Phase 1's exit criteria name a UART banner, a GPIO `0xA5` marker and three cold boots. AI inference is not in them. Phase 2's goal states the trap to avoid in its own words: "not CSR-only tests". A demo that ran the CSR smoke test could not be presented as "the AI works" without contradicting the file.
3. **The IRQ that is not wired.** In `asic_top.v` the AI engine's done interrupt is not connected to the PLIC. The file tracks it twice: Phase 2 "M-mode IRQ + AI DONE ISR: Partial", and in the core roadmap "wire xAI completion → PLIC → handler (Phase 2)".

**Figure 3: A claim checked against the file.**
```mermaid
flowchart TD
    C["Claim for a review or demo:<br/>the AI engine works"] --> Q1{"Which phase are we in?"}
    Q1 --> P1["Phase 1: exit = 3 cold boots,<br/>UART banner, GPIO 0xA5"]
    P1 --> Q2{"Is AI inference in the<br/>current exit criteria?"}
    Q2 -- no --> Q3{"Is it listed as queued?"}
    Q3 -- yes --> A1["Say: CSR and data-path smoke pass,<br/>inference is queued for Phase 2"]
    Q3 -- no --> A2["Add it to the file first,<br/>then decide the phase"]
    Q2 -- yes --> A3["Show the evidence:<br/>test name and summary line"]
```

## What Changed

| Without the file | With the file |
|------------------|---------------|
| Deferred items scattered in comments and chats | One file per tree, declared the source of truth |
| "Mostly done" | Binary exit criteria per phase |
| Speculative features drift in | Queued section with the condition for scheduling (e.g. dual-core) |
| Finished items deleted | Struck through with the evidence that closed them |
| Status reported by hand | Product SoC: tracker CSV and README generated from logs and the plan, each row with repo evidence |

For the product SoC the tracker now holds 204 items. Counted by kind:

**Figure 4: Items in docs/engineering_tracker.csv by kind.**
```mermaid
pie showData
    title engineering_tracker.csv rows by kind
    "E4 signoff check" : 113
    "Open" : 23
    "Closed" : 23
    "E4 gate" : 17
    "E4 task" : 13
    "Decision" : 8
    "Moved to E4" : 7
```

**Figure 5: Phase gates.**
```mermaid
flowchart LR
    P1["Phase 1<br/>Genesys2 demo"] -->|"3 cold boots, UART banner,<br/>GPIO 0xA5, no re-synth"| P2["Phase 2<br/>xAI product"]
    P2 -->|"frame in, result on UART,<br/>from a release tag"| P3["Phase 3<br/>ASIC signoff"]
    P3 -->|"frozen tag, summaries PASS,<br/>waivers documented"| TO["Tapeout"]
    Q["Queued: ucode ISA, observability CSRs,<br/>128-bit AXI, dual-core"] -.->|"scheduled only when<br/>its condition is met"| P2
```

## Repro / Checklist
Look at the files:

```bash
cd soc-platform
sed -n 1,60p SoC64/Archive/Simple_RISCV_System/OPEN_TASKS.md
grep -n "~~" SoC64/Archive/Simple_RISCV_System/OPEN_TASKS.md        # finished items
grep -n "Queued" -A3 SoC64/Archive/Simple_RISCV_System/OPEN_TASKS.md
awk -F, 'NR>1{print $1}' docs/engineering_tracker.csv | sort | uniq -c       # tracker by kind
```

- Every TODO in RTL or TB code either gets fixed now or becomes a line in the file.
- Every phase has exit criteria a script or a person can check with yes/no.
- Deferred is not optional: put deferred items in "Queued" with the condition that schedules them.
- Strike through finished items and name the evidence (a make target, a summary file, a commit).
- Review the file when a phase gate is discussed, and before any external claim.
- Keep one file per tree. A second roadmap in slides or chat will drift.

## Lessons
1. Deferred work that is written down is a plan. Deferred work that is not written down is a defect waiting for a customer.
2. Stubs are safe only next to a sentence that says they are stubs.
3. Binary exit criteria end "mostly done" arguments.
4. A "Queued" section with conditions stops speculative features without losing the idea.
5. As the project grows, generate the status from evidence (logs, plan data) instead of editing it by hand.

## CTA
Create one `OPEN_TASKS.md` at the root of your bring-up repo today. Add three phases with yes/no exit criteria, a "Queued (not scheduled)" section, and move every TODO you can find into it.
