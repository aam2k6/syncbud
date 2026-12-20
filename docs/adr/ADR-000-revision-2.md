# ADR-000: Revision 2 (upfront onboarding and the Best-Fit Hobby Selector) and pre-M0 document fixes

- Status: Accepted
- Date: 2026-12-20
- Decided by: Akul (product owner)

## Context

Revision 2 of the build runbook (`PROMPT.md`, section R) replaced the Earned-Questions engine with upfront hobby onboarding, an always-available hobby drawer and an automatic Best-Fit Hobby Selector. Each of the 13 rows in section R changes something the earlier SRS said, so Akul had to approve them before M0. A review of the SRS against the runbook before M0 also turned up a few conflicts and gaps, which are fixed here.

## Decision 1: Section R, rows 1 to 13, approved as written

All 13 rows are approved without edits:

1. Design principles: "Ask once, upfront, and make it fun" and "Best fit by default, your choice always".
2. Five-step game-style onboarding, 1–5 hobbies, median at or under 90 s. **First visit to first interactive component within 2 minutes at p75 is accepted**, even though it is slower than the old 30 s target (NFR-UX-1).
3. Earned-Questions engine removed; replaced by FR-SEL-1 to 11 and FR-PROF-1 to 7.
4. FR-INT-8 (Bradley-Terry) becomes Must; FR-INT-5 defines profile hobby fields; new FR-INT-10 (async profiler jobs).
5. Deterministic build ladder; short loop driven by rule-based session energy.
6. Mapper cache key is concept + Hobby Schema + depth path.
7. Data model: profile, pairwise, onboarding, selection and seed tables added; Earned-Questions tables removed.
8. API: onboarding, hobby search, profile CRUD, pairwise, hobby-fit and override endpoints, `hobby_status` SSE events.
9. ML: ERS model, ask bandit and `river` removed; selector threshold and optional re-ranker added. Akul takes on labelling 40 golden selection cases.
10. New NFRs in SRS 11.1.
11. Onboarding, profile and selection analytics events.
12. Milestones M0, M2, M3 and M6 re-scoped as described.
13. Glossary, risks and traceability updated.

## Decision 2: The four open defaults, approved

| Default | Value |
| --- | --- |
| Fit-score weights | Coverage 0.35, systematicity 0.30, verifier 0.20, preference 0.15. Starting values; M6 tunes them on replay data. |
| Hobby caps | 5 during onboarding, 10 in the profile. |
| Minimum in onboarding | At least one hobby, or "Teach me plain". |
| Removing a hobby | Keeps its history by default. The learner can tick "Also delete history for this hobby". |

## Decision 3: Pre-M0 document fixes, approved and applied to `docs/SRS.md`

| Fix | Change in the SRS |
| --- | --- |
| Guest identity | 2.2 now matches FR-ONB-2: a signed guest token sent as a bearer token, not a cookie. |
| "Delete history" scope | FR-PROF-5 and 9.3: the per-hobby purge removes only the learner's own builds and the transcripts of those builds, the user and co-built mappings they own, and evidence tagged with the hobby. Shared system mappings stay. To make owned mappings findable, `mappings` gains a nullable `user_id` (null for system mappings). |
| Reranker | `bge-reranker-base` (about 1 GB) replaced by the `ms-marco-MiniLM-L-6-v2` cross-encoder in the worker pods. See ADR-003. The 13.4 memory budget is unchanged. |
| NFR-PERF-2 local-only path | The 25 s guess is dropped. M1 measures the uncached local-model path and an ADR sets a realistic p95 target. Streamed progress stays required. |
| New learners | Session energy uses a population default for median interactions per minute until the learner has 3 sessions; evidence decay uses a fixed 7-day starting half-life until a concept has an FSRS stability. See ADR-004. |
| Preview timeout | FR-HOB-7 and 4.2 step 5: the preview waits at most 10 s for a verified mapping, then Start continues without it. |
| Versus tie-break | FR-HOB-6: when two candidate pairs are equally close, choose the pair whose hobbies have had fewer comparisons. |
| Runbook | The "revision 40" references are removed from `PROMPT.md`. |

## Decision 4: Source of truth

From 2026-12-20 the authoritative SRS is `docs/SRS.md` in this repository. It is no longer exported from an external document. Changes go through reviewed commits, and changes of substance get an ADR.

## Decision 5: Answers to the M0 plan questions (2026-12-20)

| Question | Decision |
| --- | --- |
| A2UI version | Pin A2UI v1.0 with `@a2ui/react`. FR-UI-1, FR-UI-2 and the A2UI links are updated (ADR-001). |
| Docker | Use the Docker Engine installed inside Ubuntu in WSL2. No Docker Desktop. |
| Node | Node 24 LTS, installed with fnm. PROMPT.md section 3 is updated. |
| Tooling | `gh` installed and signed in; WSL2 memory raised to 9 GB. Akul stops the unrelated `driftguard` k3d cluster while working on SyncBud; Claude Code never touches it. |
| New M0 dependencies | Approved as listed in `docs/plans/M0.md` section 5, provided each is OSI-licensed or free and recorded in `THIRD_PARTY.md`. Anything else needs approval first. |
| Purge and transcripts | Transcripts of purged builds are deleted too (FR-PROF-5, 9.3). |
| ADR-004 thresholds | Kept: own median after 3 sessions; population median once 30 learners qualify. |
| Local GPU | Optional, local development only, CPU-only by default and for every latency target (ADR-005). |

## Consequences

- M0 starts from the approved SRS. The git history holds the baseline SRS as received (first commit) and these fixes as a separate commit, so the diff is reviewable.
- NFR-UX-1 dashboards and the M2 usability test use the 2-minute p75 target.
- The selector reads its weights from configuration and logs them with every selection (FR-SEL-9), so M6 can change them without a code change.
