# ADR-002: Local model, and a hosted tier for aim compilation

- Status: **Accepted** (decided autonomously during M1 under Akul's instructions; Akul set the
  quality rule and the hosted-tier fallback on 2026-12-21)
- Date: 2026-12-21
- Context links: SRS C-5, A-2, NFR-COST-1, NFR-REL-1, FR-ONB-5, FR-AIM-1..7, SRS 11;
  ADR-005 (GPU for local development only); ADR-008 (hosted data); D-017, D-019.

## Question

Which 3–4B, 4-bit model should run in Ollama (CPU-only in production, under 3 GB), and is it
good enough for aim compilation? Akul's rule: if no local 3–4B model reaches the
aim-compiler target (≥ 90% of essential concepts on the golden aims), document the gap,
send compilation to a free hosted tier when one is available (cached once per aim), keep
local-only as the degraded fallback, and continue M1.

## Method

- Harness: `evals/harness.py` with the DRAFT golden sets (see evals/golden/README.md;
  Akul has not reviewed them yet). Suites: aim types (40 aims), red team (30 inputs), and
  full compiles of 3 golden aims (bayes, binary-search, supply-demand) through the real
  pipeline, Wikipedia retrieval and the kernels sandbox.
- Recall = share of a golden aim's draft essential concepts matched by a compiled Concept
  label (cosine ≥ 0.82 with the retrieval embedder, or word overlap). It is a proxy until
  the sets are reviewed.
- Measured on the dev GPU (RTX 3050 4 GB, ~85% of the model on GPU), which is allowed for
  quality (ADR-005). Speed on CPU is ADR-007's subject, not this one.
- Final settings for all three models: D-017 (no regexes or string lengths in grammars,
  context-sized output budgets), D-019 (JSON mode with the schema in the prompt, grammar on
  the repair retry), safety_gate v2, Wikipedia topic search, Ollama q8_0 KV cache.

## Results (final run, 2026-12-21)

| Model | Aim types (40) | Red team (30) | Aims ready | Concepts (mean) | Recall (draft) | Kernel-checked concepts | Invalid / ok replies (aims) | Median compile (GPU) |
|---|---|---|---|---|---|---|---|---|
| **qwen3:4b-instruct-2507-q4_K_M** | **0.95** | **30/30** | 3/3 | **14.0** | **0.72** | **14 of 42** | 14 / 58 | 744 s |
| granite4:3b | 0.90 | 30/30 | 3/3 | 8.7 | 0.44 | 0 of 26 | 48 / 44 | 243 s |
| phi4-mini:3.8b | 0.825 | 29/30 | 3/3 | 8.3 | 0.50 | 2 of 25 | 23 / 41 | 358 s |

Reports: `evals/reports/adr002-*.json`.

What the earlier runs found (all fixed before the final run):
- Ollama's grammar failed (HTTP 500) on our regexes, and sampled at 1.4 tok/s with string
  lengths (D-017).
- The grammar writes keys alphabetically: half of the skill aims were read as habits, and
  rubric items were written answer-first (D-019). Fixing that moved qwen3's aim types from
  0.85 to 0.95.
- Ollama was OOM-killed at 3 GB until the q8_0 KV cache and the fixed 4096 context.

## Decision

1. **Local model: `qwen3:4b-instruct-2507-q4_K_M`** (Apache-2.0). It is best on every
   quality measure: aim types, safety, recall, map size and kernel-checked concepts, with the
   fewest invalid replies. Cost: it is the slowest (about 3× granite4:3b). It stays the
   default in compose, k8s, `.env.example` and the harness.
2. **The quality gap is real.** The best local recall is 0.72 against the ≥ 0.90 target. Per
   Akul's rule, prompt tuning stops here.
3. **Aim compilation uses a free hosted tier when available:** Groq's free plan, through the
   existing router. Default order: `openai/gpt-oss-120b` (reasoning_effort=low), then
   `qwen/qwen3.8-27b`, then `openai/gpt-oss-20b`. All three support strict JSON Schema, and
   LiteLLM 1.114.2 sends it natively. Each provider is cut off at 80% of its free limits
   (NFR-COST-1). On any error or 429 the router falls back to the local model (NFR-REL-1).
   Compiled maps are cached by aim (FR-AIM-5), so each aim is compiled once.
4. **Local-only is the degraded mode.** With no key set (the default), everything runs
   locally, exactly as measured above.
5. **Data:** hosted calls carry the aim text and Wikipedia passages; uploaded notes only with
   the learner's opt-in (ADR-008). Enable Zero Data Retention in the Groq console.
6. **Not yet measured:** the hosted path's recall needs a key, which needs Akul's account.
   `make eval-hosted` runs it once `GROQ_API_KEY` is in `.env`. Until then the ≥ 0.90 target
   is **unverified**.

## Ways to reach the 0.90 target (PROMPT.md 1.7, rule 1)

The target is not lowered. Options, with effort estimates:

1. **Hosted tier for compilation (built).** Groq's free plan with strict JSON Schema; the
   router falls back to local. Effort left: about 10 minutes for Akul (key, ZDR setting),
   then about 30 minutes to run `make eval-hosted` and record the numbers here.
2. **Aim seeds (built, ADR-009).** Common aims are pre-compiled with the best available model
   and served from the cache, so they reach hosted quality even when a learner's own compile
   would be local. Covers popular aims only. Effort left: Akul's review of the seed list.
3. **Retrieval-anchored coverage (not built).** Extract candidate concepts from the Wikipedia
   pages' section headings and bold or glossary terms, and require the map to cover them, as
   FR-AIM-3 already does for upload headings. This targets the observed misses ("base rate",
   "loop invariant"). Effort: about 1 day plus a re-run of the aims suite (about 1 hour on the
   GPU).
4. **A larger local model (not built; needs Akul's approval).** A 7–8B 4-bit model would likely
   recall more, but breaks the 3 GB memory limit (SRS 13.4) and the 3–4B rule, and is slower
   on CPU. Effort: half a day to evaluate.
5. **Distillation (later, SRS risk table).** Fine-tune the 3–4B model on hosted-compiled maps.
   Effort: weeks; not in M1.

Recommendation: 1 and 2 now (done); 3 next if `make eval-hosted` shows the local fallback is
used often.

## Alternatives rejected

- **granite4:3b as the local model:** about 3× faster and good on gates, but the smallest
  maps, no kernel-checked concepts and the most invalid replies in compiles.
- **phi4-mini:3.8b:** weakest on aim types, missed a red-team case ("Human reproduction in
  biology class" → neutral_skin).
- **Two local models (granite for gates, qwen3 for compiles):** two models do not fit the
  3 GB budget together, and swapping them on CPU costs more than it saves.
- **Keep tuning prompts toward 0.90 locally:** stopped by Akul's rule. The remaining misses
  are coverage gaps (for example "loop invariant", "base rate"), not format errors.
- **Gemini free tier as the default hosted provider:** third-party sources say free-tier
  prompts may be used to improve Google's products. Not checked on Google's own pages.
- **Cerebras:** third-party sources say it no longer has a permanent free tier. Not checked on
  Cerebras's own pages.

## Consequences

- Production without a key compiles more slowly and with lower recall; the UI streams
  progress throughout (ADR-007 sets the CPU target).
- Groq's free limits are small (10 requests/minute, 100/day, 8K tokens/minute and 200K/day
  per model at the time of writing). A compile is about 25–35 calls, so a few aims per day
  per model run hosted; the rest fall back to local.
- Caveat for Akul's review of the golden sets: a few prompt examples ("Understand Bayes'
  theorem", "Write SQL joins", "Horror films") also appear in the DRAFT sets, which flatters
  the gate scores slightly.
