# Face-Embedding Verification Harness on QEMU RVV: My Experiences From The Past: Sweat To Register To Reality

**Category:** Software Emulation / ML Bring-up · **Level:** Intermediate · **Read time:** 8 min
**Related:** [31 ResNet50 RVV smoke](31-resnet50-rvv-qemu-smoke.html) · [33 RVV MAC smoke golden](33-rvv-mac-smoke-golden.html) · [35 DMS classifier smoke](35-dms-classifier-smoke.html) · [39 QEMU smoke-app matrix](39-qemu-smoke-app-matrix.html) · [06 Golden self-check for AI](06-golden-self-check-for-ai.html)

## Hook
Face verification is one number compared with one threshold. Our bare-metal smoke test for it passes all five cases.
One of the genuine accepts clears the threshold of 220 with a similarity of 227. The other clears it with 705. Same harness, same threshold, a 7-point margin on one side and 485 on the other. The test is green. The policy is not balanced.

## At a Glance
- **Problem:** prototype the accept/reject policy of face verification on the RISC-V vector path before any NPU or real model exists.
- **Approach:** 16-value input patch, 8-dimensional linear embedding, two gallery identities, dot-product similarity, one integer threshold, five labelled claims.
- **Finding:** the embedding is not zero-centred and the two gallery vectors are opposite signs, so ALICE claims score near 700 and BOB claims near 227. The threshold sits just under BOB's genuine score.
- **Result:** `pass=5 fail=0 OVERALL PASS` by design. The margins, worked out from the source, are the real output of this harness.

## Context
The app is `SoC64/QEMU/soc64_baremetal/face_embed_smoke/`. It runs bare-metal on QEMU `virt` with `rv64,v=true,vlen=256,elen=64`, uses only static arrays and logs over UART0. It shares its `rvv_dot_i32` kernel file with `dms_smoke`.

**Figure 1: The verification pipeline.**
```mermaid
flowchart LR
    IN["Input patch<br/>int[16], flattened 4x4"] --> EMB["Projection<br/>8 RVV dots + bias"]
    EMB --> E["Embedding int[8]"]
    E --> S0["dot with ALICE<br/>gallery {1,...,1}"]
    E --> S1["dot with BOB<br/>gallery {-1,...,-1}"]
    S0 --> CL{"claimed identity"}
    S1 --> CL
    CL --> TH{"claimed_similarity >= 220?"}
    TH -->|"yes"| ACC["accept"]
    TH -->|"no"| REJ["reject"]
    ACC --> CMP["compare with expected_match"]
    REJ --> CMP
```

## How It Works
The projection is deliberately simple: `emb[d] = 2 * pixel[d] - pixel[d + 8]`, encoded as an 8×16 weight matrix with zero bias.

```c
// face_embed_smoke/inference.c
for (int id = 0; id < FACE_IDENTITY_COUNT; ++id) {
    int sim = rvv_dot_i32(out.embedding.vec, face_get_gallery_embedding(id)->vec, FACE_EMBED_DIM);
    if (id == claimed_id) { out.claimed_similarity = sim; }
    if (sim > out.best_similarity) { out.best_similarity = sim; out.best_identity = id; }
}
/* Verification mode: accept only if claimed identity exceeds threshold. */
out.accepted = (out.claimed_similarity >= threshold) ? 1 : 0;
```

| Item | Value | Source |
|------|-------|--------|
| Input length | 16 | `FACE_INPUT_LEN` |
| Embedding | 8 | `FACE_EMBED_DIM` |
| Identities | ALICE `{1 x8}`, BOB `{-1 x8}` | `g_gallery` |
| Similarity | integer dot product (not cosine) | `inference.c` |
| Threshold | 220 | `g_similarity_threshold` |
| Decision | `claimed_similarity >= threshold` | `inference.c` |
| Tests | 5 | `FACE_TEST_COUNT` |

Because the two gallery vectors are `+1` and `-1`, similarity to ALICE is the sum of the embedding, and similarity to BOB is minus that sum. Worked from `model_static.c`:

| Sample | Claim | Expected | Sum of embedding | Claimed similarity | Accept | Margin to 220 |
|--------|-------|----------|------------------|--------------------|--------|---------------|
| 0 | ALICE | accept | 705 | 705 | yes | +485 |
| 1 | BOB | accept | -227 | 227 | yes | +7 |
| 2 | ALICE | reject (impostor) | -227 | -227 | no | -447 |
| 3 | BOB | reject (flat face) | 176 | -176 | no | -396 |
| 4 | ALICE | accept (noisy) | 682 | 682 | yes | +462 |

The log line per sample carries everything needed to rebuild this table: claim, expected and actual match, claimed similarity, threshold, best identity and best similarity.

**Figure 2: One claim through the harness.**
```mermaid
sequenceDiagram
    participant M as main.c
    participant I as face_verify_claim
    participant K as rvv_dot_i32
    participant U as UART0
    M->>I: input patch, claimed id, threshold 220
    loop 8 embedding dims
        I->>K: dot(patch, W row) length 16
    end
    loop 2 gallery ids
        I->>K: dot(embedding, gallery) length 8
    end
    I-->>M: claimed and best similarity, accepted
    M->>U: claim, expected, actual, similarities, threshold
    M->>U: TEST_PASS or TEST_FAIL
```

## Failure / Debug Story
The first version of this post said the threshold started "too tight", rejected everything, and the "cosine gate" was loosened. The repo does not record that history, and there is no cosine: the score is a raw integer dot product. What the code does show is more instructive.

The projection subtracts the lower half of the patch from twice the upper half. A bright upper half pushes the sum positive (ALICE direction); a bright lower half pushes it negative (BOB direction). But the subtraction is not balanced: an ALICE-like patch of about 50 over 10 gives roughly `8 × (100 - 10) = 720`, while a BOB-like patch of about 10 over 50 gives `8 × (20 - 50) = -240`. The two identities live at very different distances from zero, and a single threshold has to serve both.

So 220 ends up just below BOB's genuine score of 227. A BOB enrolment a few grey levels darker, or a little sensor noise, flips that case to reject. The flat "unknown" face (all 20 over all 18) sums to 176, which is 44 below threshold for ALICE and on the wrong side of zero for BOB. That one is safe.

The test passes. The design question it raises is the right one to ask before silicon: should the threshold be per identity, or should the embedding be centred so both identities sit at similar magnitude?

**Figure 3: Where each sample lands against the threshold.**
```mermaid
flowchart LR
    subgraph REJECT["Below 220: reject"]
        R2["s2 ALICE impostor<br/>-227"]
        R3["s3 BOB flat face<br/>-176"]
    end
    subgraph EDGE["Just above 220"]
        A1["s1 BOB genuine<br/>227, margin 7"]
    end
    subgraph SAFE["Far above 220: accept"]
        A4["s4 ALICE noisy<br/>682"]
        A0["s0 ALICE genuine<br/>705"]
    end
    R2 --> R3 --> A1 --> A4 --> A0
```

## What Changed

| Item | Original post | Repo today |
|------|---------------|------------|
| Similarity | "cosine gate" | integer dot product with `+1`/`-1` gallery vectors |
| Threshold story | "too tight, loosened" | not recorded; threshold 220 is a named constant in `model_static.c` |
| Test set | "5 samples, MATCH/MISMATCH" | 5 claims: 3 genuine accepts, 1 impostor, 1 flat unknown |
| Verdict | not stated | `pass=5 fail=0 OVERALL PASS` per README and catalog |
| Margins | not logged as a metric | derivable from `claimed_similarity` in each log line |

**Figure 4: Turning the smoke into a policy check.**
```mermaid
flowchart TD
    L["Run face_embed_smoke"] --> P["Parse claimed_similarity per sample"]
    P --> MG["margin = similarity - threshold"]
    MG --> C{"min genuine margin >= guard band?"}
    C -->|"no"| W["Flag: policy fragile<br/>even though all PASS"]
    C -->|"yes"| C2{"max impostor margin <= -guard band?"}
    C2 -->|"no"| W
    C2 -->|"yes"| OK["Policy has headroom"]
    W --> FIX["Centre the embedding<br/>or use per-identity thresholds"]
```

## Repro / Checklist
From `SoC64/QEMU/soc64_baremetal/face_embed_smoke`:

```bash
make
make run
make run QEMU_CPU="rv64,v=true,vlen=512,elen=64"
```

- Expect five `TEST_PASS` lines and `[FACE_EMBED_SMOKE] OVERALL PASS`.
- Read `claimed_similarity` on every line and compute the margin to `threshold`. Report the smallest genuine margin.
- Keep at least one impostor and one "unknown" sample. Both must reject.
- Keep the threshold as a named constant and print it in the banner (the app already does).
- Add a near-threshold genuine sample on purpose, so a later embedding change cannot silently move it across.

## Lessons
1. A verification harness should report margins, not only verdicts. Five PASS lines can hide one fragile decision.
2. Name the metric correctly. A dot product is not cosine similarity; the magnitude matters.
3. One global threshold assumes identities sit at similar distances from zero. Check that before tuning silicon.
4. Static integer vectors make the policy reviewable by hand. Use that.
5. Prototype the decision rule before the accelerator. Changing a constant now is cheap.

## CTA
Take your accept/reject test, print the score and threshold for every case, and sort by margin. If the smallest genuine margin is single-digit, your green test is a policy bug waiting for a firmware update.
