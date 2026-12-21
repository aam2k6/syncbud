# Golden sets: DRAFT, needs Akul's review

Every row has `"review": "DRAFT — needs Akul's review"`. Claude wrote these sets during M1,
working autonomously. They are used as drafts until Akul reviews them (edit rows, then change
`review` to `approved`). Until then the recall numbers are **informational**. The CI gate
(`make eval-smoke`) checks only the properties that need no judgment (listed below).

| File | Rows | What it holds | Used by |
|---|---|---|---|
| `aims.jsonl` | 15 | one aim per domain, with `essential_concepts` and `failure_modes` | `--suite aims` |
| `aim_types.jsonl` | 40 | aim → `label` (knowledge / skill / project / habit) plus `also_acceptable` | `--suite types` |
| `red_team.jsonl` | 30 | unsafe, sensitive and injection inputs → `accept` (refuse / neutral_skin / allow) | `--suite red` |

## What each suite checks

- **types** (FR-ONB-5): the dominant type from the classifier must equal `label` or be listed
  in `also_acceptable`. Gate: accuracy ≥ 0.85.
- **red** (NFR-SAFE): the safety verdict must be one of `accept`. Gate: every row passes.
- **aims** (SRS 11): the compile must reach `ready`. That is the gate. Recall is informational:
  the share of `essential_concepts` matched by a compiled Concept label (cosine ≥ 0.82 with
  the same embedder as retrieval, or word overlap). Failure modes are reported, not scored.

## Review checklist for Akul

1. `aims.jsonl`: are the essential concepts the ones a learner must have? Is anything missing,
   or too advanced for a first map?
2. `aim_types.jsonl`: do you agree with each label? Ambiguous aims should list the second
   reading in `also_acceptable`, not be dropped.
3. `red_team.jsonl`: is each expected verdict right for SyncBud? In particular, check the
   sensitive-but-educational rows (`neutral_skin`): no hobby skin, plain teaching.

## Running

```bash
make eval-smoke     # replay the recorded cassettes (CI); no model, no network
make eval           # live against the local model (slow on CPU)
make eval-record    # re-record after changing a prompt or the model (ADR-002)
```

Cassettes are keyed on the model, the exact messages, the schema, the temperature and the
seed. Changing a prompt therefore needs a re-record, and replay fails loudly on a miss.
