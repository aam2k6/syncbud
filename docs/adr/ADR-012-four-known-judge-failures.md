# ADR-012: Four known failures of the recall judge, for "M1.5 part 1" only

- **Status:** ACCEPTED FOR THE PULL REQUEST BY A REVIEWER, 2026-12-30. Akul was asked and delegated the decision ("ask reviewer"). Akul has not
  accepted it in person: the four names and this ADR are shown at the merge, and an explicit yes there confirms both.
- **Details:** D-114.

## Context
The judge decides whether a label on a map covers an essential idea. Its check on labelled pairs allows no wrong answer. judge.v4 gets 110 of 113 right (3 false
matches), and 6 of 7 when asked without other names. A repair takes 3 days of free quota or more and may fail.

## Decision
A temporary exception to that check (working rule 1). `evals/golden/matcher_known_failures.json` lists exactly these four:
1. supply-demand: "shift of a curve versus movement along it" / "Shifts in Demand" (false match)
2. quadratics: "quadratic formula" / "Derivation of quadratic formula" (false match)
3. photosynthesis: "oxygen release" / "Water splitting (photolysis)" (false match)
4. photosynthesis, judge alone: "Calvin cycle" / "Light-Independent Reactions" (miss)

Unchanged: the 0.90 target, `recall_met` = false, and zero tolerance for any other wrong answer.

## Conditions
- The pull request says: "110 of 113 right, 3 false matches; judge alone 6 of 7; four known failures: [names]. Recall 0.546 hosted, 0.755 local, probably too high." Never just "passed".
- No fifth name. A new failure means the judge is repaired.
- The list is emptied when the judge is repaired, and before M1.5 closes.
- Until then the recall scores decide nothing: not key terms v3 (0.784 against 0.631), not 0.90, not a prompt or a model.

## Consequences
No credit in the two reports rests on the four links, but similar mistakes are credited ("Simple Linear Model" for slope and intercept, "Time Period" for compounding period).
Without those, by the reviewer's reading: hosted 0.491, local 0.728.

## Rejected
Repairing first (3 days or more before anything merges, while no claim in the pull request rests on a high score); a limit above zero (hides new failures); removing pairs.
