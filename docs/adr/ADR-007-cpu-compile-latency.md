# ADR-007: Uncached local-only compile latency on CPU (NFR-PERF-2)

- Status: **Proposed** (measured in M1, 2026-12-22; needs Akul's approval as a target change
  under working rule 1)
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
  the details stage retries missing concepts once. Effect on quality: every map finished with
  all its concepts, but in "Plate tectonics" both attempts timed out for one batch, so **3 of
  its 13 concepts have no quiz questions** (the other five maps are complete). Each timeout
  also wastes up to 180 s.
- D-031 removed the queue-time timeouts but not the total: Ollama serves one request at a time
  either way, so the work is serial. Time grows with concept count (about 90–120 s a concept).
- n = 6 uncached runs; p95 is taken as the maximum: **1,293 s (21.5 min)**.

## Decision (proposed)

1. **NFR-PERF-2 uncached local-only CPU target: p95 ≤ 22 minutes for a full map** (up to 13
   concepts) on a 4-core-class x86_64 CPU, with progress streamed at least every 60 s. This is
   the measured value, not an aspiration; it replaces the 25 s guess, which was never reachable
   on a 4B model on CPU.
2. This target is about the **whole map**. The learner-facing goal moves to the **first
   verified lesson**: M1.5 adds a progressive compile (skeleton first, then the details of the
   first concept, then the rest in the background) and cuts the calls per compile. M1.5 sets a
   first-lesson target: **< 2 min hosted**; the local CPU first-lesson number is measured there.
3. The local per-call timeout stays at 180 s for now. Raising it to 300 s would save the 6
   retries (about 6 × 180 s of lost work) but would hide a stuck Ollama for longer; M1.5
   shortens ConceptDetails output instead (smaller batches, a tighter token budget), which
   fixes the cause, and must leave no concept without quiz questions.
4. Seeds (ADR-009) and the shared cache keep common aims on the 10–30 s cached path.

## Rejected alternatives

- **Keep the 25 s target:** a 4B model on CPU generates about 8–12 tokens/s; one map is
  roughly 10k output tokens, so 25 s is impossible without hosted help or a GPU. Keeping an
  unreachable target would make the gate meaningless.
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
