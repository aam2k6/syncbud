# ADR-011: Trial of recovering ideas that the drafts did not agree on (FR-AIM-4)

- **Status now (2026-12-30): TRIAL ENDED, condition C failed on precision, the step is off (D-113).**
- **Status before:** ACCEPTED AS A TRIAL (Akul, 2026-12-26: "do whatever the reviewer says"). SRS
  unchanged; FR-AIM-4 stays an open deviation. This does not approve the merge or an SRS change.
- **Date:** 2026-12-26. Details and results: D-092.

## Context
FR-AIM-4 (Must) keeps only nodes and edges found in at least 2 of 3 drafts. That vote drops
essential ideas. The recovery step adds at most 5 single-draft ideas, with that draft's links,
within the cap of 15. As written, FR-AIM-4 is not met while the step is on. The independent
reviewer's verdict on changing the SRS: **not yet**; keep it as a trial.

## Decision
Keep the step on branch `m1.5-recall` as a trial until the M1.5 gate. Revert it if C or D fails.

**Amendment, PROPOSED 2026-12-28 (takes effect only with Akul's yes on E at the merge):** the step may merge to main before the
M1.5 gate, as "M1.5 part 1, target not met". The 0.90 target, FR-AIM-4 and the SRS stay unchanged, M1.5 stays open, and A, B, C, D and E
must all hold first. If C fails, or Akul says no, the step is switched off before the merge. See D-107.

Order of work (reviewer, 2026-12-26): A and B, D, C, E, then H, G and F last.

Before merge to main:
- **A.** No links between sibling or reversed concepts. Holds on the 7 replayed hosted aims; word
  order now counts too ("Binary to Decimal" / "Decimal to Binary"), with tests.
- **B.** Lost failure modes come back even when the list, or the mode itself, is full. Tests.
- **D.** Local CPU compile at 14-15 concepts within ADR-007's p95 of 22 minutes: CPU only, nothing
  else running, at least 3 aims that really reach 14-15 concepts, the worst time taken as p95.
  **Passed narrowly 2026-12-26: 18.4, 19.6 and 20.9 min at 15 concepts (D-093).**
  Missed after D-108 (2026-12-28): 25.8, 25.5 and 25.8 min. **Met again after D-109 and D-111 (2026-12-29): 15.7, 17.8 and 16.4 min, 15 concepts each.**
  First, because it is the likeliest to fail (estimate 21-29 min) and a lower cap changes C.
- **C.** All 15 tuning aims on real compiles (not a simulation), hosted and local, with recover.v1
  frozen: recall rises, precision falls by at most 0.02, no map over 15, 0 pending.
  **FAILED on precision, 2026-12-30 (D-113):** 0.864 against a limit of 0.888. The step is off before the merge, so E is not asked.
- **E.** Akul accepts the unmet Must explicitly. Accepted for the trial on 2026-12-26; asked again,
  as its own question, at the merge.

Before the SRS wording changes, also:
- **H.** A person (Akul, or someone Akul names) marks every recovered concept and its links on the 15
  aims, about 40 concepts, after C: at least 95% on aim and no wrong prerequisite that locks a
  lesson.
- **G.** Stability: at least 5 aims (8-10 if quota allows) compiled twice with new draft seeds.
  Measure: concepts in both maps divided by concepts in either, one fixed matching rule, with
  and without the step on the same drafts. The mean may fall by at most 0.05 (fixed before the
  run, not to be loosened); the change in recall between the two compiles is reported too.
- **F.** Held-out aims, once, everything frozen, with and without the step: recall up by at least
  0.10, precision down by at most 0.02 (fixed before the run).

Precision in C and F comes from a judge that has not passed its own check (D-088): validate it
first, or let H decide precision.

The SRS change should then also cover the other concepts and edges outside the vote. The
reviewer's wording, for use only after A-H pass:

> Self-consistency: generate 3 candidate graphs, cluster nodes by embedding (cosine of at least
> 0.85), and keep nodes and edges that appear in at least 2 candidates. If too few nodes agree,
> the candidate that agrees most with the others is used and the map is recorded as a fallback.
> After the vote, a separate review call may add at most 5 concepts that appear in only one
> candidate or were worded differently, within the map cap. An added concept takes the
> prerequisites and failure modes that the candidates gave it, only where both ends are the same
> concept in the map; if there are none, it is placed after its nearest concept. No added edge
> may create a cycle or contradict a voted edge. Added concepts, and edges without 2 votes, are
> recorded as such. Concepts from sources or uploads (FR-AIM-3) and edges added only to connect
> the graph are exempt from the vote and also recorded.
>
> Acceptance: unit tests on synthetic candidates (2-of-3 vote; fallback; at most 5 additions and
> never over the cap; no edge between sibling concepts; no cycle; failure modes restored; a
> failed review call leaves the voted map unchanged). The golden-aim report lists added concepts,
> with recall and precision with and without them.

## Rejected
- Changing the SRS now: it would make a result measured on already studied aims permanent.
- Reverting now: hosted recall returns to 0.552 on the 7 aims before C and D are tested.
