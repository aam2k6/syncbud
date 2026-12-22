# ADR-009: Aim seeds pre-compiled into the shared aim-graph cache

- Status: **Accepted** (Akul's request, 2026-12-21; built in M1)
- Date: 2026-12-21
- Context links: SRS FR-AIM-5 (shared cache, cosine ≥ 0.92), FR-HOB-10 (the hobby-seed
  pattern this copies), NFR-PERF-2, NFR-COST-1; ADR-002 (hosted tier), ADR-008 (data).

## Context

An uncached compile takes minutes on the local CPU model (ADR-007). Many learners ask for the
same aims (data structures and algorithms, probability, operating systems, databases, basic
physics and chemistry). The shared aim-graph cache already serves any learner whose aim is
within cosine 0.92 of an earlier upload-free compile, but the first learner of each aim waits.

## Decision

1. **Seed file** `data/seeds/aim_seeds.yaml`: 30 common aims, each with an id, the aim text and
   aliases (other common phrasings). It is validated on load (ids, 3–200 characters, no URLs,
   no duplicates) and by a test. DRAFT: needs Akul's review.
2. **Storage:** each seed's graph is stored in `aim_graphs` once per phrasing (aim plus aliases)
   as cacheable rows with `seed_id` and `provenance` (migration 0004). The usual nearest-match
   lookup then finds it. A cache hit copies the graph into the learner's own aim, so seed rows
   are never referenced by aims and can be replaced in one transaction.
3. **Compile:** a seed is compiled like any aim: safety, aim type, Wikipedia grounding, three
   skeletons, consensus, details, kernel checks. The cache lookup is skipped. It runs under a
   fixed **system user** (migration 0004, `kind = 'system'`; the API never authenticates it)
   because grounding rows belong to an aim. The temporary aim is deleted afterwards; its
   retrieval rows cascade, and the graph keeps its source list.
4. **Best available model:** with a Groq key, a seed is compiled through the hosted tier while
   Groq has used less than **50% of its daily free limit** (`SYNCBUD_SEED_HOSTED_SHARE`), so
   learners keep the rest. Otherwise it is compiled locally.
5. **Provenance and refresh:** each seed records its tier (`hosted`, `mixed`, `local`), the
   providers, the local model, the prompt versions and its phrasings. A seed is recompiled when
   it is missing, when the prompts or its text changed, or when a better tier is available
   (local → hosted). Otherwise it is kept.
6. **Nightly job:** an ARQ cron job in the compile worker at 03:00 UTC. It compiles seeds one
   at a time within a 4-hour budget (`SYNCBUD_SEED_BUDGET_S`), so the worker's second job slot
   stays free for learners. Seeds not reached carry over to the next night; one failing seed
   does not stop the rest.
7. **On demand:** `make seed-aims` (options: `ARGS="--only bayes,heaps --force"`) runs the same
   job once in a one-off worker container.
8. **Hosted minute limits:** Groq's free tier allows 10 requests a minute, so a compile used to
   fall back to the local model after 8 calls. Background calls (compiles and seeds) now wait
   up to 90 s for the next minute window, or retry once after a 429's retry-after, before
   falling back (`quota_wait_s`). They also get a 45 s hosted budget per call. The learning
   loop keeps the immediate fallback (NFR-REL-1).

## Alternatives rejected

- **A separate Kubernetes CronJob pod.** It would duplicate the compile role's configuration
  and memory (another ~300 MB on the VM). The SRS already places nightly jobs in the ARQ
  workers, as FR-HOB-10 does for hobby seeds.
- **One ARQ job per seed.** Seed jobs would fill both worker slots at night and make learners'
  compiles queue behind them.
- **Seeding only when a key exists.** Popular aims would stay slow on a local-only install.
  Local seeds are upgraded automatically once a key is added.
- **A separate seed cache table.** The existing lookup and its HNSW index already do the job;
  two columns are enough.

## Consequences

- Popular aims, and their listed phrasings, open instantly for every learner once seeded.
- Local-only seeding of 30 aims on the CPU VM takes several nights (ADR-007 measures one
  compile); with a Groq key, about 2–3 seeds per night fit in half the daily free quota.
- Seeds use the hosted quota only up to the 50% share; learners get the rest.
- Tests: `test_ADR_009_*` in the core, worker and Postgres integration suites.
