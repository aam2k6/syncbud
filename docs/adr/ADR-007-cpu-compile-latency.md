# ADR-007: Uncached local-only compile latency on CPU (NFR-PERF-2)

- Status: **Accepted with conditions** (Akul, 2026-12-22; measured in M1). See "Conditions".
- Date: 2026-12-22
- Context links: SRS NFR-PERF-1, NFR-PERF-2 ("the p95 target for this path is measured in M1 and
  set by an ADR, replacing the earlier 25 s guess"); ADR-002 (local model), ADR-005 (GPU is dev
  only), ADR-009 (aim seeds); D-031.

## Context

NFR-PERF-2 leaves the uncached, local-model-only compile target to an M1 measurement. The rule
is CPU-only (CLAUDE.md): nothing may pass only because of the GPU. Measurement tool:
`evals/compile_timing.py` against the full `make up` stack (CPU-only Ollama,
qwen3:4b-instruct-2507-q4_K_M, `OLLAMA_NUM_PARALLEL=1`, no Groq key in the worker). Aims are not
in `data/seeds/aim_seeds.yaml` or the database, so the shared cache (cosine ≥ 0.92) cannot hit.

## Measurements (dev machine, x86_64 WSL2, CPU only)

| Run | Aim | Concepts | First progress | Done |
|---|---|---|---|---|
| cached (`adr007-cpu-cached.json`) | 3 aims already in the cache | – | 0.29–1.12 s | 10–30 s |
| before D-031 | How a Bloom filter works | 7 | 0.29 s | 858.8 s |
| before D-031 | The causes of inflation | 10 | 0.29 s | 1008.5 s |
| before D-031 | How mitosis divides a cell | 11 | 0.30 s | 1085.2 s |
| after D-031 | How public-key cryptography works | 11 | 1.39 s | 1292.7 s |
| after D-031 | Plate tectonics | 13 | 0.59 s | 1086.8 s |
| after D-031 | How the heart pumps blood | 9 | 0.56 s | 950.5 s |

- NFR-PERF-1 (first progress ≤ 2 s p95) is met on every run.
- Local timeouts (180 s per call): 13 before D-031 (10 ConceptDetails, 3 GraphSkeleton, plus 13
  Ollama 500s from abandoned queued requests); 6 after D-031, all ConceptDetails, 0 Ollama
  500s. The remaining 6 are calls whose own run time exceeds 180 s (long detail output on CPU);
  the details stage retried missing concepts once with the same batch, which timed out again.
  Effect on quality: every map finished "ready" with all its concepts and every quiz in place
  (rubric concepts have check questions; math concepts use the math kernel), **but 44 of 61
  concepts (72%) silently fell back to a one-line relation and a generic "Explains X
  correctly" rubric** (before D-031: 27 of 28; after: 17 of 33). Fixed in M1 by D-032 (split
  retry); the remaining risk is condition 3 below.
- D-031 removed the queue-time timeouts but not the total: Ollama serves one request at a time
  either way, so the work is serial. Time grows with concept count (about 90–120 s a concept).
- n = 6 uncached runs; p95 is taken as the maximum: **1,293 s (21.5 min)**.

## Decision

1. **NFR-PERF-2, uncached local-only CPU, full map: p95 ≤ 22 minutes** (up to 13 concepts, a
   4-core-class x86_64 CPU, progress streamed at least every 60 s). This is a measured
   **background** number, not a learner-facing wait. It replaces the 25 s guess, which was
   never reachable with a 4B model on CPU.
2. The local per-call timeout stays at 180 s. A failed detail batch is retried in smaller calls
   (D-032) instead of a longer timeout, which would hide a stuck Ollama.
3. Seeds (ADR-009) and the shared cache keep common aims on the cached path.

## Conditions (Akul, 2026-12-22)

Learner-facing targets sit alongside the background number:

- **(a) Local first verified lesson, through the progressive compile:** measured in M1.5,
  which proposes a p95 target in an ADR-007 update.
- **(b) Cached or seeded aims open in seconds.** Proposed target: **p95 ≤ 5 s** from submitting
  the aim to an opened map, CPU-only. Measured today: 10–30 s, because a cache hit still runs
  the local safety and aim-type calls. This is not met yet; two ways to reach it, for M1.5:
  1. Look up the cache by embedding before the aim-type call, and give the safety call a short
     output budget (about 0.5 day).
  2. Store the safety and aim-type verdicts with each seed phrasing, so an exact seeded
     phrasing (normalized text) skips both LLM calls, while new text still gets a safety check
     (about 0.5 day). Both together are expected to reach the target.

  **Done in M1.5 (D-037), measured CPU-only (2026-12-23):** the cache is checked before any
  model call. An exact phrasing (a compiled aim or a seed phrasing, normalised) opens with no
  model call: 0.5-2.6 s over 13 runs (the steps are the timer's ~2 s poll). Another phrasing
  that matches the cache runs only the safety call: 2.6 s with the model loaded, 19.2 s on a
  cold model load; production now keeps the model loaded (`OLLAMA_KEEP_ALIVE=-1`). Way 2
  turned out unnecessary: every cacheable row's own key is a phrasing that passed safety or a
  reviewed seed phrasing, so "exact" needs no stored verdict. Target met for warm models.
- **(c) Hosted first verified lesson < 2 min** (already in M1.5).
- **No concept may silently end without questions or details.** On a timeout, retry with a
  smaller or split call (done: D-032, with a test). If it still fails, the map reports
  **`partial`** with the count of concepts still preparing, never `ready` (done in M1, D-032
  follow-up), and eval-smoke gates detail completeness at 100% for the recorded aims. Each
  such concept is marked "Being prepared" in the UI and filled by a background job (**done in
  M1.5, D-036**, with core, worker, API, integration and e2e tests).

## Rejected alternatives

- **Keep the 25 s target:** a 4B model on CPU generates about 8–12 tokens/s; one map is
  roughly 10k output tokens, so 25 s is impossible without hosted help or a GPU. Keeping an
  unreachable target would make the gate meaningless.
- **Keep "retry the same batch":** deterministic on CPU, a 6-concept batch exceeds 180 s
  both times (72% fallback details).
- **Measure with the GPU:** violates the CPU-only rule; production VMs have no GPU (ADR-005).
- **Set the target from the hosted path:** NFR-PERF-2 names the local-only path explicitly.
- **OLLAMA_NUM_PARALLEL > 1:** on CPU, parallel requests share the same cores; total time does not
  drop and per-call latency rises, which causes more timeouts.
- **A smaller model (1–2B) for details:** quality loss is already the main gap (ADR-002).

## Consequences

- The local-only experience for a new aim is "watch the map build for up to ~20 minutes": the
  UI must keep streaming progress (it does, NFR-PERF-1) and M1.5's progressive compile must
  give a first lesson early.
- `evals/compile_timing.py` is the repeatable measurement; reports are in
  `evals/reports/adr007-cpu*.json`.
