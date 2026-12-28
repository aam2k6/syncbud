# M3 "Mapper, Verifier, Teach, Best-Fit Hobby Selector": DRAFT plan

**Status: draft for Akul, 2026-12-28. No M3 code or spike before M2 is finished and Akul approves this plan** (or Akul explicitly allows both at once).
Scope and acceptance: PROMPT.md section 6 (M3), SRS 4.4.2, 5.2, 5.3; FR-MAP-1 to 8, FR-VER-1 to 7, FR-SEL-1 to 9 and 11, FR-LOOP-3. Not in M3: check mode in
the UI, build and probe stages (M4), FR-SEL-10 (M6).

## What a learner gets
A concept taught with one of their own hobbies, only if every check passed. "Using: chess · Change" lets them switch. If no hobby fits, plain
teaching, with the reason.

## Pre-mortem: the riskiest assumptions, each with a spike before building on it
1. **Relations cannot be matched as they are.** Both sides are free text. In the 567 recorded hosted concept details, 1,173 essential relations use
   742 different relation words, 578 of them once ("is computed as", "occurs when"). SRS 5.2.1 needs relation types and a compatibility
   table. *Spike:* map each relation to a closed list of about 15 types (causes, part of, increases with, comes before, limits, ...) with
   the direction; label 100 by hand first. Pass: at least 90% right type and direction. Without it the solver has nothing to match.
2. **Too few essential relations.** Only 2.1 per concept on average, so coverage C is mostly 0, 0.5 or 1, and `C >= 0.5` can mean one matched relation.
   *Spike:* count C and Fit over 20 concepts and 5 hobby schemas. If the fit bands do not separate, bring options to Akul (more
   relations per concept, or neighbour relations count for S); FR-SEL-2 itself is not changed.
3. **Free quota.** One full verification needs at least 2 model calls (write questions, answer them blind), and up to 3 candidates are tried: 2 to 6 calls a
   concept, 24 to 72 for a 12-concept map. The limits allow roughly 125 to 160 hosted calls a day for everything. *Spike:* measure calls and tokens for
   5 concepts. Plan: verify only when a concept is opened, plus the next one; share cached mappings between learners (FR-MAP-8); batch the
   three questions in one call.
4. **Concepts without a kernel.** The checks compare with a kernel, but most concepts have quiz questions only, and about 1 in 6 to 1 in 3 of those may
   be unfair (D-101, D-104). A verifier that trusts them inherits their errors. Needs the quiz checker (D-104) first, or a rubric judged
   by the strong model and validated on labelled mappings. *Spike:* 10 good and 10 broken mappings on concepts without a kernel.
5. **Answering "blind" is not blind enough.** The same model family writes and answers the questions, so shared mistakes pass. *Spike:* mutate 20 good
   mappings (swap, invert, drop) and count what the round trip alone catches; target for the whole verifier is 95% (FR-VER-7).

## Order of work
1. Golden data first (DRAFT): 30 concept-hobby pairs and 40 selection cases, labelled before any tuning, by two readers; part held out.
2. Relation types and the compatibility table (risk 1).
3. Generate mode with CP-SAT, up to 3 alternatives, boundary card; benchmark 300 ms p95 for 150 hypotheses.
4. Verifier with the mutation suite in CI. **Nothing is shown to a learner before the verifier passes its 95%.**
5. Selector: cheap pass, ranking, at most 3 verifications, plain fallback, cache, log.
6. Teach components and the switcher, to `docs/design/DESIGN.md`; plain fallback first.
7. Onboarding preview with a verified mini analogy (at most 10 s wait).

## What needs Akul
- Approval of this plan; the look of the Teach screen; rating the 30 golden mappings (at least 80% acceptable).

## Depends on
- M2 merged (hobby schemas, profile, drawer). M1.5: mapping quality is measured on the maps of the day and again after recall improves; a higher
  recall changes maps, so cached mappings are rebuilt with them.
- New dependency: OR-Tools (Apache-2.0, named in the SRS); check arm64 wheels first.
