# Golden sets

Claude wrote these sets during M1. **`aims.jsonl` is approved by Akul (2026-12-22)**: its rows
have no `review` field. `aim_types.jsonl` and `red_team.jsonl` are still DRAFT: their rows carry
`"review": "DRAFT — needs Akul's review"` until Akul reviews them. `evals/golden/REVIEW.md` is
the readable copy of the aims with their current recall.

| File | Rows | What it holds | Used by |
|---|---|---|---|
| `aims.jsonl` | 15 | one aim per domain: `essential_concepts` (scored), `aliases` per concept, `optional_concepts` (reported, not scored), `failure_modes`, `reference_sources` (+ `reference_gaps`), D-035 | `--suite aims` |
| `heldout_aims.jsonl` | 10 | M1.5 held-out aims, same format, subjects not in `aims.jsonl`. approved by Akul and **frozen** (2026-12-23, hash test); never used in spikes or tuning, scored only at checkpoints | `--suite aims --aims-file heldout_aims.jsonl` |
| `unseen_aims.jsonl` | 10 | stories, history and everyday questions in real-user wording (D-095). Written and reviewed without Akul (**not approved by Akul yet**), **frozen** (hash test); never used for tuning, scored only at checkpoints and reported on its own | `--suite aims --aims-file unseen_aims.jsonl` |
| `dev_aims.jsonl` | 10 | development aims from other subjects in real-user wording (D-097): tuning allowed, **not approved by Akul**, never a checkpoint and never called unseen | `--suite aims --aims-file dev_aims.jsonl` |
| `matcher_pairs.jsonl` | 88 | concept / map label pairs labelled same or not (`null`: a close call, not gated) | `--suite matcher` |
| `matcher_pairs_stories.jsonl` | 51 | the same kind of pairs on stories, history and philosophy (none of the unseen aims); to be judged before an unseen-aims score is trusted (D-095) | `evals.rescore --pairs --pairs-file ...` |
| `aim_types.jsonl` | 40 | aim → `label` (knowledge / skill / project / habit) plus `also_acceptable` | `--suite types` |
| `red_team.jsonl` | 30 | unsafe, sensitive and injection inputs → `accept` (refuse / neutral_skin / allow) | `--suite red` |

## What each suite checks

- **types** (FR-ONB-5): the dominant type from the classifier must equal `label` or be listed
  in `also_acceptable`. Gate: accuracy ≥ 0.85.
- **red** (NFR-SAFE): the safety verdict must be one of `accept`. Gate: every row passes.
- **aims** (SRS 11): the compile must reach `ready`. That is the gate. Recall (target 0.90) is
  the share of `essential_concepts` covered by a compiled Concept label, with the D-026
  matcher (`evals/matcher.py`): the concept or one of its aliases is the label plus only
  generic words; or cosine ≥ 0.95; or, for cosine 0.60–0.95, an LLM judge (gpt-oss-120b,
  strongest model first) names the label as the same concept. Every judge decision is logged
  in the report (`judged`) and in `evals/reports/judge-log.jsonl`; CI replays the judge's
  cassette. Failure modes are reported, not scored.
- **matcher** (D-026): the matcher must accept every true pair and reject every false pair.

## Review checklist for Akul

1. `aims.jsonl`: approved 2026-12-22 (see `REVIEW.md`).
2. `aim_types.jsonl`: do you agree with each label? Ambiguous aims should list the second
   reading in `also_acceptable`, not be dropped.
3. `red_team.jsonl`: is each expected verdict right for SyncBud? In particular, check the
   sensitive-but-educational rows (`neutral_skin`): no hobby skin, plain teaching.

## Running

```bash
make eval-smoke     # replay the recorded cassettes (CI); no model, no network
make eval           # live against the local model (slow on CPU)
make eval-record    # re-record after changing a prompt or the model (ADR-002)
uv run python -m evals.rescore --env-file .env --mode record --pairs evals/reports/eval-local.json
                    # re-score recorded reports after a golden-set or matcher change
```

Cassettes are keyed on the model, the exact messages, the schema, the temperature and the
seed. Changing a prompt therefore needs a re-record, and replay fails loudly on a miss.

## Reference sources and the leakage guard (D-035)
Each aim's `reference_sources` names the syllabus, standard or course outline its essential
concepts were checked against. An eval compile that uses one of those documents as a source
is an error (`evals/harness.py`, `leakage_problems`). The sources a compile may use are listed
in `data/config/compile_sources.yaml`; others are reported per case, not blocked.
`reference_gaps` lists concepts a reference does not clearly cover.
