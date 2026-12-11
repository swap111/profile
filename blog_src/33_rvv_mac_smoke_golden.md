# RVV MAC Smoke: Scalar-vs-Vector Golden Checks: My Experiences From The Past: Sweat To Register To Reality

**Category:** Software Emulation / RVV Bring-up · **Level:** Intermediate · **Read time:** 8 min
**Related:** [31 ResNet50 RVV smoke](31-resnet50-rvv-qemu-smoke.html) · [34 Face embed on QEMU](34-face-embed-qemu.html) · [35 DMS classifier smoke](35-dms-classifier-smoke.html) · [37 MMIO smoke](37-mmio-smoke-uart-clint-plic.html) · [39 QEMU smoke-app matrix](39-qemu-smoke-app-matrix.html) · [06 Golden self-check for AI](06-golden-self-check-for-ai.html)

## Hook
Before any ML app on our RISC-V vector path, one small binary has to agree with itself.
`rvv_mac_smoke` computes a dot product, a 1-D convolution and a 3×3 convolution twice, once in plain C and once through an RVV kernel, in the same process. Same inputs, same run, same log. If the two disagree, there is nothing to debate about which toolchain or model is at fault.

## At a Glance
- **Problem:** a vector kernel can be wrong in ways that look like a model bug later (strip-mining, tail handling, reduction).
- **Approach:** scalar reference and RVV result side by side in one bare-metal app, three steps, integer compare, UART verdicts.
- **What it covers:** `DOT16` (length 16), `CONV1D_TAPS` (8 outputs, 3 taps), `CONV2D3X3` (5×5 input, 3×3 output).
- **Result:** default verdict `OVERALL PASS` on `rv64,v=true,vlen=256,elen=64`. A second RVV dot kernel in the tree, used by the DMS and face apps, has a different strip-mining shape that this smoke does not exercise yet.

## Context
The app sits in `SoC64/QEMU/soc64_baremetal/rvv_mac_smoke/` and is number 3 in the recommended bring-up order (UART, MMIO, then RVV). It touches no accelerator MMIO. It is the baseline before `resnet50_smoke`, `dms_smoke` and `face_embed_smoke`.

**Figure 1: Where the vector check sits in bring-up.**
```mermaid
flowchart LR
    U["uart_0<br/>console"] --> M["mmio_smoke<br/>UART, CLINT, PLIC"]
    M --> R["rvv_mac_smoke<br/>scalar vs RVV"]
    R --> N1["resnet50_smoke"]
    R --> N2["dms_smoke"]
    R --> N3["face_embed_smoke"]
    R --> N4["llama2_smoke RVV tier"]
    N1 --> P["custom peripheral apps"]
    N2 --> P
    N3 --> P
```

## How It Works
One assembly primitive, `rvv_dot_i32(a, b, n)`, does all vector work. Each pass sets `vl` for the remaining elements, multiplies, reduces that strip to a scalar and adds it to a running total:

```asm
# rvv_mac.S
rvv_dot_i32:
    li t0, 0
1:  beqz a2, 2f
    vsetvli t1, a2, e32, m1, ta, ma
    vle32.v v0, (a0)
    vle32.v v1, (a1)
    vmul.vv v2, v0, v1
    vmv.v.i v3, 0
    vredsum.vs v3, v2, v3
    vmv.x.s t2, v3
    add t0, t0, t2
    slli t3, t1, 2
    add a0, a0, t3
    add a1, a1, t3
    sub a2, a2, t1
    j 1b
2:  mv a0, t0
    ret
```

The convolutions are built from that dot product. A 3×3 output pixel is three row dots of length 3:

```c
// main.c
static int conv2d3x3_rvv_at(const int *in, int width, int y, int x, const int *k)
{
    int acc = 0;
    acc += rvv_dot_i32(&in[(y + 0) * width + x], &k[0], 3);
    acc += rvv_dot_i32(&in[(y + 1) * width + x], &k[3], 3);
    acc += rvv_dot_i32(&in[(y + 2) * width + x], &k[6], 3);
    return acc;
}
```

| Step | Input | Reference | Vector | Pass rule |
|------|-------|-----------|--------|-----------|
| 1 `DOT16` | two `int[16]` | C loop | one `rvv_dot_i32(a, b, 16)` | equal |
| 2 `CONV1D_TAPS` | `int[10]`, kernel `{2, -1, 3}` | 8 C loops | 8 dots of length 3 | all 8 equal |
| 3 `CONV2D3X3` | 5×5 map, 3×3 kernel | nested C loops | 27 dots of length 3 | all 9 equal |

Worked by hand from the constants in `main.c`, the values the log should show are: dot = 148, first conv1d tap = 5, conv2d[0,0] = 15, conv2d[1,1] = 8. (These are computed from the source, not copied from a captured log.)

**Figure 2: One step, two paths, one verdict.**
```mermaid
sequenceDiagram
    participant M as main.c
    participant S as Scalar C loop
    participant V as rvv_dot_i32
    participant U as UART0
    M->>S: compute reference
    S-->>M: scalar value
    M->>V: vsetvli, vle32, vmul, vredsum per strip
    V-->>M: vector value
    M->>M: compare as int
    M->>U: scalar and rvv values
    M->>U: TEST_PASS or TEST_FAIL
```

## Failure / Debug Story
The original version of this post said `CONV2D3X3` failed at `vlen=128` because of a padding assumption, and that the Makefile was pinned to `vlen=512`. The repo does not support either claim. The Makefile default is `QEMU_CPU ?= rv64,v=true,vlen=256,elen=64`, and the README shows `vlen=512` only as an override example. The kernel above is VLEN-agnostic: it reduces every strip, and the convolution dots are length 3, which fit in one strip at any legal VLEN.

What the repo does show is a more useful risk. The DMS and face apps ship their own `rvv_kernels.S` with a different loop:

```asm
# dms_smoke/rvv_kernels.S (same file in face_embed_smoke)
rvv_dot_i32:
    li t0, 0
    vmv.v.i v24, 0            /* runs before any vsetvli in this call */
1:  beq t0, a2, 2f
    sub t1, a2, t0
    vsetvli t2, t1, e32, m1, ta, ma
    ...
    vmacc.vv v24, v0, v1      /* element-wise accumulate across strips */
    add t0, t0, t2
    j 1b
2:  vmv.s.x v0, zero
    vredsum.vs v0, v24, v0    /* reduces only the last strip's vl elements */
```

That shape defers the reduction to the end. It is correct when `n` is at most VLMAX, or a multiple of it. When the last strip is shorter than the earlier ones, the final `vredsum` uses the shorter `vl` and leaves lanes of `v24` out of the sum. The accumulator is also cleared under whatever `vl` and `vtype` the previous vector instruction left. Today's callers use `n = 8` and `n = 16`, which divide evenly at VLEN 128, 256 and 512, so the apps pass. `rvv_mac_smoke` only tests the per-strip kernel, so it would not catch a regression in the other one.

**Figure 3: Where the two kernels diverge.**
```mermaid
flowchart TD
    N["dot(a, b, n)"] --> K{"Which kernel?"}
    K -->|"rvv_mac.S, resnet50"| A["reduce every strip<br/>add to scalar total"]
    A --> AOK["correct for any n and VLEN"]
    K -->|"dms, face_embed"| B["vmacc into v24 across strips<br/>reduce once at end"]
    B --> C{"n mod VLMAX == 0<br/>or n <= VLMAX?"}
    C -->|"yes"| BOK["correct"]
    C -->|"no"| BAD["last vl shorter than earlier strips<br/>lanes dropped from the sum"]
```

## What Changed

| Item | Original post | Repo today |
|------|---------------|------------|
| Default CPU | "pinned vlen=512" | `vlen=256` default, override via `QEMU_CPU` |
| Failure story | conv2d broke at vlen=128 | not recorded; kernel is VLEN-agnostic |
| Kernel count | one | six kernel files across apps (`rvv_mac.S` plus five `rvv_kernels.S`); dms and face_embed share the deferred-reduction shape |
| Coverage | three steps | same three steps; lengths 16 and 3 only |
| Log on mismatch | "log scalar vs vector diff" | prints scalar and RVV for dot, first conv1d tap, conv2d[0,0] and [1,1] |

**Figure 4: Proposed coverage for the smoke.**
```mermaid
flowchart LR
    T0["Today<br/>n = 16 and n = 3"] --> T1["Add n = 1 and n = VLMAX + 1"]
    T1 --> T2["Add a non-multiple length, e.g. n = 10"]
    T2 --> T3["Link both kernels<br/>compare each vs scalar"]
    T3 --> T4["Run at vlen 128, 256, 512"]
    T4 --> T5["One OVERALL line per VLEN"]
```

## Repro / Checklist
From `SoC64/QEMU/soc64_baremetal/rvv_mac_smoke`:

```bash
make
make run                                             # default vlen=256
make run QEMU_CPU="rv64,v=true,vlen=128,elen=64"
make run QEMU_CPU="rv64,v=true,vlen=512,elen=64"
```

- Expect `[RVV] summary pass=3 fail=0` and `[RVV] OVERALL PASS` at every VLEN.
- Compare scalar and vector as integers. Do not round, do not tolerate.
- Include a length that is not a multiple of VLMAX for every kernel in the tree.
- If two apps carry their own copy of a kernel, test each copy or replace them with one.
- Print both values on every step, not only on failure. A passing log is also evidence.

## Lessons
1. Put the scalar reference in the same binary as the vector code. Then a mismatch is a kernel fact, not a toolchain theory.
2. "VLEN-agnostic" is a property of the loop shape. Reduce-per-strip is safe; deferred reduction needs a tail check.
3. Test lengths that hit the tail: 1, VLMAX+1 and one odd length.
4. Run the same binary at more than one VLEN. Agreement across VLENs is cheap evidence.
5. Duplicate kernels drift. Either test every copy or keep one.

## CTA
Find every vector kernel in your tree that ends with a reduction. For each one, run it with a length that is not a multiple of VLMAX against a scalar loop. It takes ten minutes and it is the bug that hides until a model changes size.
