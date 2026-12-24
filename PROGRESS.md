# SyncBud progress

Updated after every working step, so work can resume from here.

## Active branch (Akul, 2026-12-23: M2 in parallel while M1.5 waits on hosted quota)
- Active: `m2-hobbies` again since 00:35 UTC 2026-12-24 (earlier 21:10-00:00 UTC 2026-12-23):
  M1.5 spent today's hosted quota by 00:28 UTC (D-061 on m1.5) and resumes 00:30 UTC
  2026-12-25. Own Compose project `syncbud-m2`; the worker image is tagged `:m2` via a local
  override so M1.5's `:dev` image is untouched.
- Design review (Akul, 2026-12-24): direction approved; nine fixes done (D-063), screenshots
  re-shot into docs/design/review/ (now with 6-aim-waiting). Akul approved the waiting page;
  versus and preview still under his review: no other new M2 UI until he confirms.
- Akul's answers (D-064), in order: friendly seed names (done); seed and linking review page
  (docs/review/M2-seeds-and-linking.md) and usability script (docs/usability/M2-test-script.md)
  (done); guest-to-account merge with mocked OAuth (done on the API, D-065; sign-in button
  held with the other new UI); waiting-page polish (done, D-066; also fixed an A2UI gate bug
  found by fuzzing). All gates green; e2e 10 passed; screenshots re-shot (1006e49).
- Akul's decisions (2026-12-24, D-067/D-068): seeds (follow-up chips, Pokémon once, 3 replaced),
  design review 2 fixes and Sign in: done, e2e 14 passed. Design review closed.
- D-069 done: thin articles borrow the parent's; people by their work only (red-team test,
  live check on 3 people). D-070: token clock-skew leeway (intermittent 401s in tests).
- Linking (D-075..D-081): pooled over held-out 1-7 = 0.931 (229/246), 95% CI 0.892-0.956; unseen set 7 = 0.937, CI 0.848-0.975. Akul's goal met. Seed list approved (D-078).
- Next on M2: pre-warm the new seeds, web wired to the real profile API (chips send QIDs).
- M1.5 hosted run 2 resumes at 00:00 UTC 2026-12-25.
- Switch back to `m1.5-recall` at 00:30 UTC 2026-12-25 (after the pre-warm): the pairs-gate
  judge fix, then hosted run 2 within the D-061 token budget. Never two Docker stacks at once.

## M2 Interest Profiler, onboarding and hobby drawer (branch `m2-hobbies`)
- Pre-warm after the seed review (17:26-17:49 UTC): 379/379, 0 failures; Ready-on-pick 97.4% (369/379; target 95%). Demo doc docs/demos/M2.md drafted.
- D-083 (quotes cited under the wrong number or nearly verbatim still count as evidence): Ready-on-pick 97.4% -> 99.2% (376/379).
- D-084 (Akul): every citation stores the exact source text cut from the passage (`Citation.quote`), never the model's quote; a near-match whose differing words hold a negation or number is rejected. Pre-warm rebuilds unquoted schemas within its budget (next pre-warm run).
- D-085 (Akul): hobby choice mode (best fit by default, favourites first as a setting, reason label) written into SRS 4.4.3 / FR-SEL-12 to 14 (+ change log, section 16), PROMPT 5.11 and M6, and docs/plans/M6.md. Built in M6, not now.
- M2 gate, local parts (evening 2026-12-24): all met (docs/plans/M2.md). Injection 3/3 on the final code, integration 9/9, screens re-shot. Left for Akul: usability test, screenshot approval, OAuth apps.
- Draft PR #4 (Akul, 2026-12-24): CI runs on every push; all checks green at 60f0b2f. Akul merges after the M2 gate.
- Second-reader verdicts recorded (D-082): pooled top-1 unchanged (0.931), strict 0.907 -> 0.919. The witcher item accepted by Akul.
Plan: [docs/plans/M2.md](docs/plans/M2.md). Local model and cassettes only.

### Running jobs

### Open: linking below target (FR-INT-1, rule 1)
- Honest held-out top-1 0.792 twice (held-out 1 after D-054, held-out 2 after D-055);
  target 0.85. Diagnostic: 3 of 8 misses are retrieval (descriptive suffixes such as
  "films", "novels"), 4 are same-named items (golden review for Akul), 1 a real pick error.
  D-056 (suffix-free search) on fresh held-out 3: 0.75. D-057 (restate) 0.667 and twice the
  latency: reverted. Answer-key convention (exact narrower item vs broader article) needs
  Akul's decision before the next attempt; then (c) hosted pick after M1.5, or (b).

### Done
- First pre-warm (2026-12-24 00:36-06:06 UTC, local qwen3-4b on CPU, 5.5 h): 381/381 seeds
  cached, 372 ready (>= 3 elements), 9 thin_sources, 0 errors. Seed Ready-on-pick: 97.6%
  (target >= 95%), measured on the cache by QID; the API pick check comes with the web e2e.
- Plan with pre-mortem (spikes A-E). LESSONS.md read.
- Spike E passed: every token pair and all 360 skin hues reach WCAG AA in both themes.
- Design system (D-040): DESIGN.md, semantic tokens, Bricolage Grotesque + Atkinson
  Hyperlegible Next, Lucide icons; onboarding, Home, drawer, aim and concept pages restyled
  and checked from screenshots (desktop/mobile, light/dark; `e2e/screens.spec.ts`). e2e 10/10
  with axe. M2 runs its own Compose project (`COMPOSE_PROJECT_NAME=syncbud-m2`): the
  `syncbud` volume holds M1.5's migration 0006, which main does not have.
- Spikes A-D (docs/plans/M2.md). Screenshots for Akul's review: docs/design/review/.
- Backend (2026-12-23 evening):
  - D-043 Bradley-Terry weights (FR-INT-8): MM fit with a weak prior, reorder as adjacent
    swaps; synthetic choices recover the true order.
  - D-044 linking (FR-INT-1): hinted Wikipedia + Wikidata candidates, the local model picks;
    live 7/8 on spike A's strings (miss: Dune -> franchise).
  - D-045 tree (FR-INT-2): depth >= 2 for 15/15 of spike B's hobbies (13/15 before fixes).
  - D-046 cited extraction (FR-INT-3, FR-INT-6): lean pass 15/15 cited elements on Knitting,
    Badminton, Chess, 47-56 s each on CPU; instruction-like passages never sent.
  - D-047 migration 0007 (hobby tables) + profile store/service (FR-INT-5, FR-INT-8): cap 10,
    soft delete + purge, profile hash; same scenario on memory and Postgres.
  - FR-INT-4 global cache (nodes by QID+depth, versioned schemas, stale after 30 days).
  - D-048 resolve job (FR-INT-10, FR-PROF-4): statuses + hobby_status events, retries.
  - D-049 profile API: list, add (queues profiling), remove/purge, pairwise, child chips.
  - D-050 archetype fallback (FR-INT-9): six cited archetypes from their own articles; thin
    and unknown hobbies carry the archetype and a one-line invite.
  - D-051 seeds (FR-HOB-2): 381 resolved seeds (DRAFT for Akul), served on the onboarding
    cards; fixed linking's label lookup (Wikidata `mul` labels).
  - D-052 typeahead (FR-HOB-3): seeds then Wikidata, cached a day, Wikidata capped at 1 s.
  - D-053 go deeper / rename (FR-PROF-2): PATCH route, deepen job (next chips + node schema).
  - D-058 seed pre-warm: nightly cron + `make prewarm`, local model only, rule-6 progress
    and stall error (not run yet: ~5.3 h CPU for a cold cache).
  - D-059 full schema in the background after Ready (kept only when richer).
  - Golden linking set (60 strings, DRAFT for Akul; QIDs pinned by `--freeze`) and
    `evals/linking.py`; real-model injection fixture `evals/injection.py` (FR-INT-6).

### Next (backend, while the design is in review)
- Web: chips and search results send their QID (the API takes it since D-058); run the
  first pre-warm overnight; measure FR-HOB-10's 95% seed hit rate after it.
- Web e2e against the real seed chips (the API test checks the chips the e2e picks).
- After M1.5 merges: rebase; migration 0007 revises 0006.

## Merged: M1 Aim Compiler, kernels and plain loop (branch `m1-aim-compiler`)

Plan: [docs/plans/M1.md](docs/plans/M1.md) · decisions: [docs/DECISIONS.md](docs/DECISIONS.md).
Akul: autonomous run, no approval stop; deploy prepared only.

### Running jobs (CLAUDE.md rule 6; read the log first when past the expected finish)
- None.

### Done
- ADR-007 accepted with conditions: uncached local CPU compile 859-1293 s (n=6), p95 22 min (background); first
  progress 0.3-1.4 s. D-031 cut timeouts 13 -> 6; D-032 split retry fixes 72% silent detail fallbacks;
  maps with leftovers are "partial" (migration 0005), eval-smoke gates details_complete = 100%;
  per-concept "preparing" + background fill and the learner-facing targets are blocking M1.5.
- Plan and decision log written (D-001 to D-015 so far).
- Schemas: 45 JSON Schemas; source schemas also ship in the Python package (`load_schema`).
- Kernels: `math` (12 families x 3 surfaces, SymPy/Fraction, safe answer parsing), `code`
  (nsjail harness, settrace trace, differential FR-KER-6), `POST /run`. Seccomp profile =
  Docker default + namespace syscalls; `make kernels-smoke` 12/12 in the container.
  ADR-006 (AppArmor + host setup) PROPOSED, needs Akul.
- Router: LiteLLM transport (lazy import), hosted budget 8 s then local (NFR-REL-1), 80% cut-off
  (NFR-COST-1), one repair retry, LLM + HTTP cassettes, 6 versioned prompts with `<data>` wrapping.
- Worker split in two roles (D-010): compile ~310 MB, retrieval ~370 MB (measured).
- Retrieval: uploads (magic-byte sniffing, pypdf), Wikipedia client, chunking, fastembed
  embedder/reranker (lazy), hybrid search with RRF; in-memory store (Postgres in step 6).
- Compiler: LangGraph pipeline, consensus, deterministic repair, heading coverage, code
  differential, cache (D-011 source kinds, D-012 compiler shape).
- API + store: migration 0002 (13 tables, HNSW + tsvector), Postgres learning store, uploads
  (raw body, D-013), aims, map, concepts, actions, rate limits, SSE compile progress (D-014).
  Worker roles wired in compose (`worker`, `worker-retrieval`); `make test-integration` 3 pass.
- Web: ScenarioCard, ConceptGraph, TraceStepper, CodeBlock in the zod gate + catalog; aim
  composer with notes upload, Home aims list, aim page (live progress, map, sources), concept
  page (teach card + loop); onboarding submits the aim. 44 vitest (fast-check fuzz), line
  coverage 90.8% (gate 70%), `next build` ok (D-015). e2e spec updated, not yet run on stack.
- Evals: DRAFT golden sets (15 aims / 40 aim types / 30 red team), harness (`evals/harness.py`,
  replay/record/live; kernels via the real sandbox), shared gates module. First run found two
  real bugs, both fixed (D-017): Ollama 500s on regex `pattern` grammars; output budget larger
  than the 4096 context made the 4B model loop. `make eval-smoke / eval / eval-record`.
- ADR-002 runs exposed: string lengths in grammars (1.4 tok/s), Ollama OOM at 3 GB (q8 KV fix),
  Wikipedia query = whole aim (topic extraction), one-line model code (clean-up), and grammar
  keys in alphabetical order (D-019: JSON mode + schema in prompt, grammar on the repair).
- ADR-002 accepted: qwen3 4B (types 0.95, red 30/30, recall 0.72 < 0.90 target). Per Akul's
  rule: optional free Groq tier for compilation (off without a key; `make eval-hosted`).
- ADR-008 (Akul's decision): notes stay local unless the learner opts in; migration 0003,
  PATCH /v1/me/settings, composer toggle + notice, SRS FR-AIM-1 / NFR-PRIV-2, ZDR step.
- Working rules added (PROMPT.md 1.7, CLAUDE.md); docs/LESSONS.md seeded; M1 pre-mortem with
  spikes in docs/plans/M1.md; ADR-002 lists 5 ways to reach the 0.90 target.
- ADR-009 aim seeds: data/seeds/aim_seeds.yaml (30, DRAFT), migration 0004 (seed rows, system
  user), nightly ARQ cron 03:00 UTC + `make seed-aims`, provenance and tier upgrades,
  background calls wait for Groq minute windows. Seed-match spike 9/18 → 17/18 at 0.92.
- Akul's ADR-002 decisions (2026-12-21): coverage check approved, larger local model declined,
  more hosted capacity approved, distillation deferred to M6. Built: Cloudflare Workers AI as
  the second free tier (D-022; only provider of 8 that qualified), coverage check from source
  headings (D-023), paired recall in the harness, Wikipedia 429 retry.
- Integration suite green on Postgres (5/5); migrations 0003–0004 round-trip.
- Local recording (all grounded after fixes): recall 0.64. Hosted (`make eval-hosted`, Groq):
  0.585 vs local 0.707 on the same 9 aims; Groq ran out after ~9 aims/day. Both miss 0.90.
- Root cause: drafts copied the Wikipedia outline; second page often off-topic. Spikes on 5
  aims: prompt-only 0.653 (dropped); one best-title page + drafts without Wikipedia passages
  0.813 → adopted as D-025 (committed). Fixed on the way: Ollama OOM (D-024), Wikipedia
  errors in HTTP 200, network retry, ungrounded aims counted as errors, `.env` parsing.
- D-025 local recording of all 15 aims done (old matcher 0.727). Golden aims reviewed and
  approved by Akul (aliases, content changes; REVIEW.md). New recall matcher (D-026: strict
  containment, embedding >= 0.95, gpt-oss-120b judge 0.60-0.95, per-question decision cache,
  91 labelled pairs). Main-topic Wikipedia page wins (D-027, fixes vaccines). Consensus falls
  back below 60% of the median draft (D-028, binary-search 0.17 -> 0.40). Workers survive a
  slow Redis connect (D-029).
- Re-score done (approved set, batched gpt-oss-120b judge, 277 decisions): local D-025 0.753,
  local pre-D-025 0.616, hosted pre-D-025 0.514 vs 0.90 (ADR-002). Matcher 89/89 (D-033).
- eval-smoke: 15/15 ready, details_complete 1.0 (quadratics + supply-demand re-recorded for the
  D-032 split retries). e2e 10/10. Kernels smoke, lint, mypy, unit + integration tests green.
- Next: push, PR, CI green, report; then M1.5 (branch m1.5-recall).
- Hard stops for Akul: Cloudflare token + account id (optional); GitHub/cluster secrets and
  deploy steps; `SYNCBUD_HTTP_USER_AGENT` in deploy config if wanted. Groq key + ZDR: done.
- Infra prepared (D-016): OpenTofu (validated), cloud-init, k8s base + prod overlay
  (kubeconform clean), manual `deploy.yml` (actionlint clean), CI infra job, deploy steps doc.
- Test-only answer key for the browser loop e2e (D-018); `learning.spec.ts`; `make up-e2e`.
- Docs: THIRD_PARTY (139 py / 466 js, all free), VERSIONS, CLAUDE gotchas, README, `make model`.

### Next (in order)
1. ~~Schemas~~  2. ~~Kernels + seccomp~~  3. ~~Router + prompts + cassettes~~ (ADR-002 with
   evals in step 8)  4. ~~Retrieval~~
5. ~~Compiler~~  6. ~~API + migration~~  7. ~~Web~~  8. ~~Evals: finish ADR-002 comparison →
   record 15 aims with the winner → record e2e cassettes via the stack → ADR-007 CPU timing~~
9. ~~Infra (prepared)~~  10. ~~Run e2e on stack, docs/demos/M1.md~~, push, PR, CI green, report

## M0 review fixes (merged, PR #2)

## M0 Foundations (merged, PR #1)

Plan: [docs/plans/M0.md](docs/plans/M0.md)

### Done and verified
- Monorepo: uv workspace (Python 3.12), pnpm workspace (Node 24 via fnm).
- `packages/schemas`: 21 JSON Schemas, Pydantic + zod codegen, round-trip tests (56 py, 53 ts).
- Spikes: A2UI v1.0 processor (needs our zod gate), AG-UI 1.0 events, nsjail in a non-root read-only container.
- `services/core`: A2UI validation + AG-UI ACTIVITY_SNAPSHOT helper.
- `services/api`: guest bearer JWT, `/v1/me`, stream tickets (60 s, single use), SSE, onboarding mock categories + progress, health/ready/metrics, Alembic 0001 (users, onboarding_runs, pgvector).
- `services/worker`: ARQ ping job. `services/kernels`: nsjail argv + smoke (5/5 PASS in compose).
- `apps/web`: onboarding (5 steps, loadout bar, versus), hobby drawer, Home with live stream, A2UI adapter + `/dev/a2ui` demo. eslint, tsc, 19 vitest, `next build` pass.
- Docker images for api, worker, kernels, web. `docker-compose.yml` (CPU only) + `docker-compose.gpu.yml`. Makefile.
- ruff, mypy strict (60 files), pytest all green. `make up`: all 7 services healthy. Migration, integration test, worker ping, SSE verified.

- e2e: 9 Playwright + axe tests pass (chromium + mobile drawer), 3 runs in a row. Fixed a real mobile bug: the drawer is now portalled to <body>.

- CI workflow (native `ubuntu-24.04-arm` image builds, gitleaks, CPU-only e2e) + docs/ci.md.
- Docs: README, CLAUDE.md, THIRD_PARTY.md, schemas README, ADR-001 spike results, VERSIONS.md, docs/demos/M0.md.
- `make up-gpu` verified (Ollama on CUDA, RTX 3050); `make bench` refuses while GPU is active.

- PR #1 open (https://github.com/aam2k6/syncbud/pull/1). CI green: all 14 jobs, including CPU-only e2e and native arm64 image builds.

### Waiting
- Akul's review of PR #1. Nothing starts on M1 until approved.

### To flag in the M0 report
- @vitest/coverage-v8 needs approval for web coverage gates (M1).
- `onboarding_runs` table added in M0 to store step timings.
- ESLint 9 is deprecated, but Next's plugins don't support 10 yet.
- Starlette warns that httpx is deprecated in TestClient ("httpx2").
- nsjail needs seccomp/AppArmor unconfined; custom profile planned for M1.
- Plain-text schema fields forbid `<`, `>` and `://`.
- Redis has no host port (6379 was taken on the dev machine); host ports are configurable in `.env`.
