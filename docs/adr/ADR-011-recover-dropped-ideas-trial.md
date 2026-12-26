# ADR-011: Trial of recovering ideas that the drafts did not agree on (FR-AIM-4)

- **Status:** ACCEPTED AS A TRIAL (Akul, 2026-12-26: "do whatever the reviewer says"). SRS
  unchanged; FR-AIM-4 stays an open deviation. This does not approve the merge or an SRS change.
- **Date:** 2026-12-26. Details and results: D-092.

## Context
FR-AIM-4 (Must) keeps only nodes and edges found in at least 2 of 3 drafts. That vote drops
essential ideas. The recovery step adds at most 5 single-draft ideas, with that draft's links,
within the cap of 15. As written, FR-AIM-4 is not met while the step is on. The independent
reviewer's verdict on changing the SRS: **not yet**; keep it as a trial.

## Decision
Keep the step on branch `m1.5-recall` as a trial until the M1.5 gate. Revert it if C or D fails.

Before merge to main:
- **A.** No links between sibling concepts. Done (wording must match as well as cosine; tests).
- **B.** Lost failure modes come back even when the list is full. Done (tests).
- **C.** All 15 tuning aims, hosted and local, with recover.v1 frozen: recall rises, precision
  falls by at most 0.02, no map over 15, 0 pending.
- **D.** Local CPU compile at 14-15 concepts within ADR-007's p95 of 22 minutes.
- **E.** Akul accepts this open deviation. Done, 2026-12-26, as a trial until the M1.5 gate.

Before the SRS wording changes, also:
- **F.** Held-out aims, once, with and without the step: recall up by at least 0.10, precision down
  by at most 0.02 (fixed now, before the run).
- **G.** Stability: at least 5 aims compiled twice with new draft seeds, with and without the step;
  the mean share of concepts common to both compiles may fall by at most 0.05 (fixed now,
  before the run).
- **H.** A person checks the recovered concepts and links on the 15 aims: at least 95% on aim and no
  wrong prerequisite that locks a lesson.

The SRS change should then also cover the other concepts and edges outside the vote: the
fallback draft (D-028), source and upload headings, and edges that only connect the graph.

## Rejected
- Changing the SRS now: it would make a result measured on already studied aims permanent.
- Reverting now: hosted recall returns to 0.552 on the 7 aims before C and D are tested.
