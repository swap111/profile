# ResNet50-Inspired RVV Smoke on QEMU: My Experiences From The Past: Sweat To Register To Reality

**Category:** Software Emulation / ML Bring-up · **Level:** Intermediate · **Read time:** 8 min
**Related:** [33 RVV MAC smoke golden](33-rvv-mac-smoke-golden.html) · [34 Face embed on QEMU](34-face-embed-qemu.html) · [35 DMS classifier smoke](35-dms-classifier-smoke.html) · [39 QEMU smoke-app matrix](39-qemu-smoke-app-matrix.html) · 95 NN FC scalar on CVA6 · [03 False PASS lessons](03-false-pass-testbench-lessons.html)

## Hook
Our ResNet50 smoke app prints `OVERALL FAIL` every time you run it. On purpose.
It is a 16-feature, 3-class classifier head on QEMU with the RISC-V vector extension. The fourth test image is built to fail, so a run that says PASS on everything would itself be the bug.

## At a Glance
- **Problem:** we wanted proof that vector dot, bias and argmax work on RVV before any accelerator or real model exists.
- **Approach:** a static FC head (`int[3][16]` weights, `int[3]` bias), four test vectors, an RVV dot kernel, and a UART log with expected, actual and all scores.
- **Twist:** image 3 is an all-zero vector with a wrong expected label. The default summary is `pass=3 fail=1 OVERALL FAIL`.
- **Result:** the same weights run as a scalar CPU test on the CVA6 SoC without the negative image. Writing this post also showed the README's sample log was stale.

## Context
The app lives in `SoC64/QEMU/soc64_baremetal/resnet50_smoke/`. It is bare-metal (`-bios none`), static (no heap, no filesystem) and runs on the stock QEMU `virt` machine with RVV enabled.

The README is explicit: this is a "ResNet50-inspired classification head smoke harness", not ResNet50 inference. The 16 features are hand-made stand-ins for post-backbone features.

**Figure 1: Where the smoke app sits.**
```mermaid
flowchart LR
    subgraph QEMU["qemu-system-riscv64 -machine virt"]
        CPU["rv64 hart<br/>v=true, vlen=256, elen=64"]
        UART["ns16550 UART0<br/>0x1000_0000"]
        RAM["RAM 0x8000_0000<br/>128 MiB"]
    end
    ELF["resnet50_smoke.elf<br/>-bios none -kernel"] --> RAM
    CPU --> UART
    UART --> LOG["Console log<br/>step lines + OVERALL"]
    subgraph APP["App modules"]
        M["main.c<br/>loop and logging"]
        I["inference.c<br/>score and argmax"]
        K["rvv_kernels.S<br/>rvv_dot_i32"]
        D["model_static.c<br/>weights, bias, images"]
    end
    M --> I --> K
    I --> D
```

## How It Works
Each class score is one RVV dot product plus a bias:

```c
// inference.c
for (int c = 0; c < CLASS_COUNT; ++c) {
    const int *w = &ctx->model->fc_weights[c * FEATURE_LEN];
    int score = rvv_dot_i32(feature_vec, w, FEATURE_LEN) + ctx->model->fc_bias[c];
    result.class_scores[c] = score;
    if (score > result.best_score) { result.best_score = score; result.predicted_class = c; }
}
```

The kernel strip-mines with `vsetvli` and reduces every strip, so it does not depend on VLEN:

```asm
# rvv_kernels.S
1:  beqz a2, 2f
    vsetvli t1, a2, e32, m1, ta, ma
    vle32.v v0, (a0)
    vle32.v v1, (a1)
    vmul.vv v2, v0, v1
    vmv.v.i v3, 0
    vredsum.vs v3, v2, v3
    vmv.x.s t2, v3
    add t0, t0, t2
```

| Item | Value | Source |
|------|-------|--------|
| Input | `int[16]` | `model_static.h` `FEATURE_LEN = 16` |
| Classes | 3 | `CLASS_COUNT = 3` |
| Bias | `{5, 3, 1}` | `g_fc_bias` |
| Test images | 4 | `TEST_IMAGE_COUNT = 4` |
| Expected labels | `{0, 1, 2, 1}` | `g_expected_labels` |
| Default CPU | `rv64,v=true,vlen=256,elen=64` | `Makefile` |
| Build flags | `-march=rv64gcv -mabi=lp64d -O0 -ffreestanding -nostdlib` | `Makefile` |

Scores worked out by hand from `model_static.c` (dot product plus bias):

| Image | Vector | Scores [c0, c1, c2] | Argmax | Expected | Verdict |
|-------|--------|---------------------|--------|----------|---------|
| 0 | class-0 aligned | [45, 27, 33] | 0 | 0 | PASS |
| 1 | class-1 aligned | [22, 51, 32] | 1 | 1 | PASS |
| 2 | class-2 aligned | [26, 24, 46] | 2 | 2 | PASS |
| 3 | all zeros | [5, 3, 1] | 0 | 1 | FAIL (intended) |

**Figure 2: One run.**
```mermaid
sequenceDiagram
    participant M as main.c
    participant I as inference.c
    participant K as rvv_dot_i32
    participant U as UART0
    M->>U: start, backend, flow, model_io, test_count
    loop image 0 to 3
        M->>I: infer_run_with_scores(image)
        loop class 0 to 2
            I->>K: dot(image, W row)
            K-->>I: partial sum
        end
        I-->>M: scores and argmax
        M->>U: step, expected, actual, scores, PASS or FAIL
    end
    M->>U: summary pass=3 fail=1
    M->>U: OVERALL FAIL
```

## Failure / Debug Story
The point of image 3 is to prove the checker can say no. An all-zero input makes every dot product zero, so the scores are just the biases `[5, 3, 1]`. Argmax is class 0. The expected label is 1. The step must print FAIL, and the summary must print `OVERALL FAIL`. If it ever prints PASS, the comparison or the logging is broken.

An earlier draft of this post quoted the failing line as `expected=2 actual=1 scores=[38,59,44]`. That line does not match the code. The README's own sample shows `scores=[38,59,44]` for image 1, but the current weights give `[22, 51, 32]` for image 1. The README sample came from an earlier set of weights and was never refreshed. The intended failing step, worked out from the current data, is:

```text
[RESNET50_SMOKE] step=4 image=3 expected=1 actual=0 scores=[5,3,1] best_score=5 FAIL
[RESNET50_SMOKE] summary pass=3 fail=1
[RESNET50_SMOKE] OVERALL FAIL
```

Treat that as the expected output to confirm on your next run, not as a captured log. The lesson is the same one the app teaches: a sample log in a README is a claim. Check it against the code.

**Figure 3: What the negative image proves.**
```mermaid
flowchart TD
    Z["Image 3 = all zeros"] --> S["scores = bias = [5, 3, 1]"]
    S --> A["argmax = 0"]
    A --> C{"0 == expected 1?"}
    C -->|"no"| F["step FAIL"]
    F --> O["summary fail=1<br/>OVERALL FAIL"]
    C -->|"yes (would mean broken compare)"| BAD["Checker is not live"]
    O --> OK["Harness can report failure"]
```

## What Changed

| Aspect | First version | Now |
|--------|---------------|-----|
| Scope statement | "ResNet50 smoke" | README says not full ResNet50, synthetic features, not trained |
| Default verdict | n/a | `OVERALL FAIL` by design, documented in the app catalog |
| Kernel | n/a | VLEN-agnostic strip-mined `rvv_dot_i32` |
| CVA6 mirror | none | `soc/software/cpu_tests/test_nn_fc_scalar.c`: same weights, scalar dot, only the 3 positive images |
| Backend split | n/a | `backend_rvv_cpu.c` is a placeholder; a backend selector is still an open task |
| README sample log | n/a | stale scores, needs refresh |

**Figure 4: Two harnesses, one model.**
```mermaid
flowchart LR
    W["Weights and bias<br/>16 x 3, {5,3,1}"] --> Q["QEMU resnet50_smoke<br/>RVV dot, 4 images<br/>expects OVERALL FAIL"]
    W --> S["CVA6 test_nn_fc_scalar.c<br/>scalar dot, 3 images<br/>expects PASS"]
    Q --> N["Proves the checker can fail"]
    S --> P["Proves the math on real RTL"]
    N --> G["Trust both results"]
    P --> G
```

The `OPEN_TASKS.md` list for this app is still open: a block-wise ResNet subset (stem and first residual block), packed `weights.bin`/`images.bin`/`golden.bin`, tolerance checks, a backend selector (`rvv_cpu`, `aie_mmio`) and an all-pass CI mode.

## Repro / Checklist
From `SoC64/QEMU/soc64_baremetal/resnet50_smoke`:

```bash
make
make run
make run QEMU_CPU="rv64,v=true,vlen=512,elen=64"   # same verdict expected at any VLEN
make debug    # QEMU waits for GDB on :1234
make gdb
```

(The README still says `SoC64/QEMU/apps/resnet50_smoke`. The directory is `soc64_baremetal`.)

- Expect `pass=3 fail=1 OVERALL FAIL`. Anything else is a regression.
- Log every class score, not only the argmax. A near-tie is visible before it flips.
- Keep the negative case in the default build, and add a separate all-pass mode for CI if you need green.
- Re-run with two VLEN values. A vector-length-agnostic kernel must give identical scores.
- Regenerate README sample logs from a real run whenever weights change.

## Lessons
1. An ML smoke test needs a case that must fail, or a constant "PASS" printer would pass review.
2. Print all scores. The margin tells you more than the label.
3. Name the scope honestly. "ResNet50-inspired head" sets the right expectation; "ResNet50 on QEMU" does not.
4. Keep the same weights in a scalar test on the real SoC. Two backends agreeing is stronger than either alone.
5. Sample logs in docs rot as fast as code. Generate them, do not type them.

## CTA
Open your ML smoke test and add one input whose correct verdict is FAIL. Run it. If your summary still says PASS, you just found the most important bug in your harness.
