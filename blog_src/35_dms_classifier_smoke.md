# Driver Monitoring System Classifier Smoke on RVV: My Experiences From The Past: Sweat To Register To Reality

**Category:** Software Emulation / ML Bring-up · **Level:** Intermediate · **Read time:** 8 min
**Related:** [31 ResNet50 RVV smoke](31-resnet50-rvv-qemu-smoke.html) · [33 RVV MAC smoke golden](33-rvv-mac-smoke-golden.html) · [34 Face embed on QEMU](34-face-embed-qemu.html) · [39 QEMU smoke-app matrix](39-qemu-smoke-app-matrix.html) · [03 False PASS lessons](03-false-pass-testbench-lessons.html)

## Hook
Our driver-monitoring smoke test documents `pass=6 fail=0 OVERALL PASS`. Its sample log shows the scores as `scores=[...]`.
When I worked the scores out by hand for this post, the drowsy frame came out CRITICAL by 30 points. Either the arithmetic is wrong or the documented verdict is. A smoke test whose expected log never contained numbers cannot tell you which.

## At a Glance
- **Problem:** validate a driver-monitoring (DMS) classification flow on the RISC-V vector path before any camera, landmark model or NPU exists.
- **Approach:** 8 named features per frame, a 4-class linear classifier (ALERT, DROWSY, DISTRACTED, CRITICAL), 6 frames, each with an expected class and an `expect_match` flag, so one frame tests the mismatch path.
- **Finding:** by hand, frame 1 (expected DROWSY) scores DROWSY 446 and CRITICAL 476. That predicts CRITICAL, which would make the run `pass=5 fail=1 OVERALL FAIL`.
- **Result:** the harness design is sound. The data needs a re-run with real scores captured, and either the frame or the weights adjusted so the drowsy case has margin.

## Context
The app is `SoC64/QEMU/soc64_baremetal/dms_smoke/`. Like the other ML smokes it is bare-metal on QEMU `virt` (`rv64,v=true,vlen=256,elen=64`), static, and logs to UART0. The features are what a DMS front end would hand to a classifier after face and landmark processing.

| Index | Feature | Meaning |
|-------|---------|---------|
| 0 | `ear_left` | left eye aspect ratio (open eyes = high) |
| 1 | `ear_right` | right eye aspect ratio |
| 2 | `mar` | mouth aspect ratio (yawn = high) |
| 3 | `yaw_abs` | absolute head yaw |
| 4 | `phone_prob` | phone-use score |
| 5 | `gaze_offroad` | gaze away from road |
| 6 | `blink_rate` | blink rate |
| 7 | `head_nod` | head nod |

**Figure 1: From features to verdict.**
```mermaid
flowchart LR
    F["Frame features<br/>int[8]"] --> C0["ALERT<br/>dot + 140"]
    F --> C1["DROWSY<br/>dot + 60"]
    F --> C2["DISTRACTED<br/>dot + 40"]
    F --> C3["CRITICAL<br/>dot + 20"]
    C0 --> AM["argmax"]
    C1 --> AM
    C2 --> AM
    C3 --> AM
    AM --> MT{"predicted == expected?"}
    MT --> OC{"matches expect_match flag?"}
    OC -->|"yes"| P["TEST_PASS"]
    OC -->|"no"| X["TEST_FAIL"]
```

## How It Works
Each class score is an RVV dot product of the 8 features with that class's weights, plus a bias:

```c
// dms_smoke/model_static.c
static const int g_weights[DMS_CLASS_COUNT * DMS_FEATURE_LEN] = {
    /* ALERT */      3,  3, -2, -1, -3, -3, -1, -1,
    /* DROWSY */    -3, -3,  3,  0, -1,  0,  3,  2,
    /* DISTRACTED */-1, -1,  0,  3,  4,  4,  0,  0,
    /* CRITICAL */  -2, -2,  3,  2,  3,  3,  2,  3
};
static const int g_bias[DMS_CLASS_COUNT] = {140, 60, 40, 20};
```

The harness checks an outcome, not only a class. `expect_match = 0` means "this frame is labelled wrong on purpose; PASS only if the prediction differs":

```c
// dms_smoke/main.c
int matched = (r.predicted_class == tc->expected_class) ? 1 : 0;
int this_test_pass = (matched == tc->expect_match) ? 1 : 0;
```

Scores worked by hand from `model_static.c` (not captured from a run):

| Frame | Expected | expect_match | Scores [ALERT, DROWSY, DISTRACTED, CRITICAL] | Argmax | Margin | Verdict by hand |
|-------|----------|--------------|-----------------------------------------------|--------|--------|-----------------|
| 0 | ALERT | 1 | [549, -337, -74, -192] | ALERT | 623 | PASS |
| 1 | DROWSY | 1 | [-21, 446, 53, 476] | CRITICAL | 30 | **FAIL** |
| 2 | DISTRACTED | 1 | [-102, -278, 768, 500] | DISTRACTED | 268 | PASS |
| 3 | CRITICAL | 1 | [-575, 506, 800, 1163] | CRITICAL | 363 | PASS |
| 4 | ALERT | 0 | [-652, 568, 854, 1248] | CRITICAL | 394 | PASS (mismatch expected) |
| 5 | ALERT | 1 | [416, -217, 8, -41] | ALERT | 408 | PASS |

**Figure 2: The log line per frame.**
```mermaid
sequenceDiagram
    participant M as main.c
    participant I as dms_infer_run
    participant K as rvv_dot_i32
    participant U as UART0
    M->>I: frame features
    loop 4 classes
        I->>K: dot(features, class weights) n = 8
        K-->>I: sum
        I->>I: add bias, track best
    end
    I-->>M: scores and predicted class
    M->>U: expected, actual, scores
    M->>U: expected_outcome, observed_outcome
    M->>U: TEST_PASS or TEST_FAIL
```

## Failure / Debug Story
The first version of this post described a feature-scale bug: one frame storing mouth-open in milli-units and another in float. That story is not in the repo. All features are plain integers in one array, with the order documented in a comment at the top of `model_static.c`.

The real issue is in plain sight. Frame 1 is the drowsy case: eyes nearly closed (20, 22), wide mouth (62), high blink rate (70) and head nod (58). Those are exactly the signals the CRITICAL row also rewards. Term by term, CRITICAL beats DROWSY on this frame in three places: it penalises closed eyes less (-2 per eye point against -3, worth +42), it rewards `gaze_offroad` (+30) and `yaw_abs` (+10). DROWSY wins back only 12 on the blink and nod pair. The dot products are 386 (DROWSY) and 456 (CRITICAL). DROWSY's larger bias (60 against 20) closes 40 of that 70-point gap, which leaves DROWSY at 446 and CRITICAL at 476.

The README's expected log for this step reads:

```text
[DMS_SMOKE] step=2 frame=1 expected=DROWSY actual=DROWSY scores=[...] expected_outcome=MATCH observed_outcome=MATCH TEST_PASS
```

The `[...]` is the tell. The expected output was written, not captured. If a run confirms the hand arithmetic, the default verdict is `pass=5 fail=1 OVERALL FAIL`, and the catalog's "OVERALL PASS" is wrong. If a run shows PASS, then the kernel is not computing the dot product we think it is, which is worse. Either way, the next step is a run with the scores in the log, not another edit to the README.

**Figure 3: Why frame 1 tips to CRITICAL.**
```mermaid
flowchart TD
    F1["Frame 1 features<br/>ear 20, 22, mar 62, yaw 5<br/>phone 0, gaze 10, blink 70, nod 58"] --> D["DROWSY dot = 386<br/>+ bias 60 = 446"]
    F1 --> C["CRITICAL dot = 456<br/>+ bias 20 = 476"]
    D --> CMP{"446 vs 476"}
    C --> CMP
    CMP --> R["argmax = CRITICAL"]
    R --> E{"expected DROWSY<br/>expect_match = 1"}
    E --> FAIL["TEST_FAIL by hand arithmetic"]
    FAIL --> ACT["Re-run, capture scores,<br/>then fix data or weights"]
```

## What Changed

| Item | Original post | Repo today |
|------|---------------|------------|
| Feature set | "ear aspect ratio, mouth open probability, phone score" | 8 named integer features, order documented in `model_static.c` |
| Scale bug story | milli-units vs float | not recorded; removed |
| Mismatch path | "MATCH/MISMATCH labels" | `expect_match` flag; frame 4 is labelled ALERT and must predict something else |
| Documented verdict | not stated | README and catalog say `pass=6 fail=0 OVERALL PASS` |
| Hand-computed verdict | n/a | frame 1 fails by 30 points |
| README sample scores | n/a | placeholder `[...]` |

**Figure 4: Making the expected log trustworthy.**
```mermaid
flowchart LR
    A["Edit weights or frames"] --> B["make run"]
    B --> C["Capture UART log with scores"]
    C --> D["Paste captured lines into README"]
    D --> E["Check min margin per frame"]
    E --> F{"every expect_match=1 frame<br/>has margin above a guard band?"}
    F -->|"no"| A
    F -->|"yes"| G["Commit data, log and README together"]
```

## Repro / Checklist
From `SoC64/QEMU/soc64_baremetal/dms_smoke`:

```bash
make
make run
make run QEMU_CPU="rv64,v=true,vlen=128,elen=64"
```

- Compare frame 1's printed scores with the table above. If they match, the default verdict is FAIL; update the frame or weights, not the README text.
- Never put `[...]` in an expected log. Paste captured output.
- Log the margin between the top two classes. A margin under a few percent of the score range is a warning.
- Keep the deliberate mismatch frame (frame 4), and make sure it stays far from the boundary (today it predicts CRITICAL by 394).
- For DMS, check overlapping classes first: DROWSY and CRITICAL share eye, mouth, blink and nod signals.

## Lessons
1. Encode domain features by name. It is what let us see, by reading the array, why frame 1 tips the way it does.
2. A `expect_match` flag is a cheap way to test the mismatch path in the same run.
3. Expected logs must be captured, not written. A placeholder in an expected log is a missing test.
4. Overlapping classes need margin checks, not just argmax checks.
5. Hand arithmetic on a tiny static model is a valid review tool. Use it before trusting a green summary.

## CTA
Open the expected-output section of your favourite smoke test. If any value in it is a placeholder or was typed rather than pasted from a run, re-run it today and paste the real output. You may find what we found.
