# ADR-004: Defaults for new learners (session energy and evidence decay)

- Status: Accepted. Akul confirmed the thresholds (3 sessions, 30 learners) on 2026-12-20; the values are still starting points (see "Calibration").
- Date: 2026-12-20
- Decided by: Akul

## Context

Two formulas in the SRS depend on per-learner history that a new learner does not have:

- **Session energy** (FR-LOOP-10) divides interactions per minute by "the learner's median". A learner in their first session has no median, or one taken from a few minutes of data.
- **Evidence decay** (7.1) uses a half-life "derived from the concept's FSRS stability". A concept gets an FSRS card only after it reaches UNDERSTOOD (FR-LOOP-11), so every evidence event before that has no stability to derive from.

## Decision

1. **Population default for median interactions per minute.**
   - Until a learner has completed 3 sessions, session energy uses a population default in place of their own median.
   - The population default is the median of per-learner medians over learners with at least 3 sessions, recomputed by the nightly job and stored in configuration with its sample size.
   - Until at least 30 learners qualify, a seed constant in configuration is used. Its initial value is set from M4 walkthrough recordings and noted here when known.
   - From session 4 on, the learner's own median over their sessions is used.
2. **Fixed starting half-life of 7 days.**
   - Until a concept has an FSRS stability for the learner, evidence decay uses h = 7 days.
   - After the first FSRS review, h is derived from the concept's FSRS stability as 7.1 describes.
   - The value lives in configuration.

## Calibration

- Both values are logged with every computation they affect.
- M5 checks the starting half-life against calibration (FR-UND-9, expected calibration error at or under 0.1). A change of value updates this ADR.
- M4 checks the energy default against the short-loop trigger rate for new learners. If new learners hit the short loop much more or less often than returning ones, the default is revisited.

## Consequences

- New learners get the same formulas as everyone else, with no special code paths beyond the two fallbacks.
- Tests cover both fallbacks: a learner in session 1 uses the population default, and a concept with no FSRS card decays with h = 7 days.
