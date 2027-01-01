# M3 "Mapper, Verifier, Teach, Best-Fit Hobby Selector": DRAFT plan

**Status: draft 2, 2026-12-28, after one independent review; needs a recheck before Akul sees it for approval.** No M3 code or spike before M2 is
finished and Akul approves this plan (or Akul explicitly allows both at once).
Scope: PROMPT.md section 6 (M3) and 5.11; SRS 4.4.2, 5.2, 5.3; FR-MAP-1 to 4, 7, 8; FR-VER-1 to 7; FR-SEL-1 to 9 and 11; FR-LOOP-3; the M3 upgrade of FR-HOB-7.
Moved to M4 with the build stage, as in PROMPT.md: check mode (FR-MAP-5, FR-MAP-6). The model is built so both modes share it (FR-MAP-3).

## What a learner gets
A concept taught with one of their own hobbies, only if every check passed. A chip names the hobby, and they can switch. If no hobby fits, plain
teaching, with the reason.

## Pre-mortem: the riskiest assumptions, each with a spike before building on it
1. **Hobby schemas have no relations today.** `profiler/extraction.py` always writes `"relations": []`, the 6 archetypes are empty too, and the
   prompt asks for elements only. The solver pairs an aim relation with a hobby relation (SRS 5.2.1), so C would be 0 for every hobby and none would
   be eligible (FR-SEL-2). *Spike:* a new prompt version that also extracts relations between the cited elements, on 5 hobbies. Pass: at least
   8 relations a hobby, each supported by a quoted source sentence, at least 90% right by hand. **Cost to plan:** all pre-warmed seed hobbies are
   rebuilt, and archetypes get hand-written relations. Best decided before M2's seeds are built in bulk.
2. **Aim relations are free text.** In the hosted answers of the recordings (435 concepts, mixed trials and prompt versions), 909 essential relations use
   574 different relation words, 440 of them once. *Spike:* map relations on both sides to a closed list of about 15 types with a direction; label
   100 by hand first. Pass: at least 90% right type and direction.
3. **Too few essential relations.** About 2.1 a concept, so C is mostly 0, 0.5 or 1. *Spike, after 1 and 2:* C and Fit over 20 concepts and 5 hobbies. If the fit
   bands do not separate, bring options to Akul; FR-SEL-2 itself is not changed.
4. **Free quota.** At least 2 calls for one verification (write questions, answer them blind), up to 3 candidates: at least 2 to 6 calls a concept, 24 to 72
   for a 12-concept map. **Not counted yet:** match proposals (FR-MAP-2), misconception probes (FR-VER-4), rubric judging without a kernel
   (FR-VER-3), alternatives (FR-VER-5). The limits allow roughly 125 to 160 hosted calls a day for everything (D-039, D-061, D-106). *Spike:* count calls
   and tokens for 5 concepts. Plan: verify when a concept is opened, plus the next one; share cached mappings (FR-MAP-8); batch questions.
5. **Concepts without a kernel.** Most have quiz questions only, and some of those are unfair (D-101, D-104). *Spike:* 10 good and 10 broken mappings on such
   concepts, judged by the strong model, validated on labelled pairs first.
6. **"Blind" answers are not blind enough.** The same model family writes and answers. *Spike:* break 20 good mappings (swap, invert, drop) and count
   what the round trip alone catches; the whole verifier must reach 95% (FR-VER-7).

## Order of work
1. Golden data (DRAFT), labelled before any tuning, by two readers, part held out: 30 concept-hobby pairs over at least 10 domains and 15 hobbies with the hard cases
   (niche, ambiguous names, thin sources; SRS 12.3), and 40 selection cases.
2. Cited hobby relations: prompt, schema check, archetypes, seeds rebuilt (risk 1).
3. Relation types and the compatibility table (risk 2).
4. Match proposals (at most 150) and generate mode with CP-SAT, up to 3 alternatives, boundary card, mapping cache.
5. Verifier, its stored report, and the mutation suite nightly in CI. **Nothing is shown to a learner before it catches 95%.**
6. Operator console: verifier reports, and a page where Akul rates the golden mappings.
7. Selector: cheap pass, ranking, at most 3 verifications, plain fallback, cache, log, `GET /v1/concepts/{id}/hobby-fit`.
8. Teach components (IconArray, StateTable, TreeBracket, NodeLinkGraph, ParamSim, PredictionCheck, BoundaryCard) with at least 2 prediction checks, readiness and
   "Let me try", to `docs/design/DESIGN.md`; plain fallback first.
9. Switcher: `POST /v1/concepts/{id}/hobby`, full check before anything is shown, add a hobby on the spot.
10. Onboarding preview with a verified mini analogy (at most 10 s wait).

## Accepted when
| Check | Step |
| --- | --- |
| At least 80% of golden mappings acceptable, rated by Akul | 4, 6 |
| Broken mappings caught at least 95% | 5 |
| An approved hobby picked in at least 80% of the 40 selection cases | 7 |
| Solver at most 300 ms p95 for 150 match proposals | 4 |
| Cheap pass at most 1.5 s p95 for 5 hobbies | 7 |
| Browser test: switching to a failing hobby shows the reason, never the failing mapping | 9 |

## What needs Akul
Approval of this plan; the look of the Teach screen; rating the 30 golden mappings.

## Depends on
- M2 merged. M1.5: measured on the maps of the day and again after recall improves; cached mappings are rebuilt when maps change.
- New dependency: OR-Tools (Apache-2.0, named in the SRS); check arm64 wheels first.
