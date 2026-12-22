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

## Re-scored on the approved golden set (2026-12-22)

The recordings above were re-scored, without new model calls, with Akul's approved golden
aims (aliases, optional concepts) and the D-026 matcher (strict containment, near-copy
embedding, gpt-oss-120b judge, now in token-sized batches of up to 12). Every judge decision
came from gpt-oss-120b (277 logged); the matcher check is 89/89 correct with 0 false matches
after D-033 (one stale pair label). Reports: `evals/reports/*.rescored.json`.

| Recording | Before (old matcher, DRAFT set) | After (D-026, approved set) | Target |
|---|---|---|---|
| Local qwen3, pre-D-025 (`eval-local.json`) | 0.640 | **0.616** | 0.90 |
| Local qwen3, D-025 (`eval-local-aims.json`) | 0.727 | **0.753** | 0.90 |
| Hosted Groq chain, pre-D-025 (`eval-hosted.json`) | 0.567 | **0.514** | 0.90 |

15/15 aims are ready in every recording. Per aim (after):

| Aim | Local pre-D-025 | Local D-025 | Hosted pre-D-025 | Missing (local D-025) |
|---|---|---|---|---|
| bayes | 1.0 | 1.0 | 0.8 | – |
| binary-search | 1.0 | 0.4 | 0.6 | halving the search interval, logarithmic time, boundary updates |
| recursion | 0.8 | 0.8 | 0.6 | recursion versus iteration |
| compound-interest | 0.6 | 0.6 | 0.6 | principal, interest rate |
| quadratics | 0.833 | 1.0 | 0.833 | – |
| newton-2 | 0.333 | 0.833 | 0.167 | free-body diagram |
| supply-demand | 0.8 | 0.6 | 0.2 | demand curve, supply curve |
| photosynthesis | 0.5 | 0.667 | 0.5 | light-dependent reactions, glucose |
| le-chatelier | 0.714 | 0.857 | 0.571 | reversible reaction |
| linear-regression | 0.667 | 0.833 | 0.667 | line of best fit |
| big-o | 0.333 | 1.0 | 0.5 | – |
| pythagoras | 0.8 | 0.4 | 0.8 | right triangle, legs, distance between two points |
| hash-tables | 0.667 | 0.667 | 0.667 | buckets, average constant-time lookup |
| modular-arithmetic | 0.2 | 0.8 | 0.2 | remainder |
| vaccines | 0.0 | 0.833 | 0.0 | herd immunity |

Findings:
- **The 0.90 target is still missed**; the best measured configuration is local qwen3 with
  D-025 at 0.753. The stricter matcher removed false credit (hosted 0.567 → 0.514) and the
  approved aliases added fair credit (local D-025 0.727 → 0.753).
- The hosted recording predates D-025 and D-027 (it scored 0.0 on vaccines from the wrong
  Wikipedia page), so hosted with the current pipeline is **not measured yet**. M1.5 starts
  with that baseline before any change.
- Misses are mostly central concepts the drafts skip or merge (demand/supply curve, principal,
  light-dependent reactions, herd immunity), not matcher errors: every miss with a candidate
  in the judge band (cosine 0.60–0.95) was judged and logged (`judge-log.jsonl`).
- Next steps are M1.5 "Recall to 0.90" (Akul approved): hosted baseline with D-025 + D-027,
  then the options below, cheapest first.

## Ways to reach the 0.90 target (PROMPT.md 1.7, rule 1)

The target is not lowered. Options, with effort estimates:

1. **Hosted tier for compilation (built).** Groq's free plan with strict JSON Schema; the
   router falls back to local. Effort left: about 10 minutes for Akul (key, ZDR setting),
   then about 30 minutes to run `make eval-hosted` and record the numbers here.
2. **Aim seeds (built, ADR-009).** Common aims are pre-compiled with the best available model
   and served from the cache, so they reach hosted quality even when a learner's own compile
   would be local. Covers popular aims only. Effort left: Akul's review of the seed list.
3. **Retrieval-anchored coverage (built, D-023; no gain with the local model).** Extract candidate concepts from the Wikipedia
   pages' section headings and bold or glossary terms, and require the map to cover them, as
   FR-AIM-3 already does for upload headings. This targets the observed misses ("base rate",
   "loop invariant"). Effort: about 1 day plus a re-run of the aims suite (about 1 hour on the
   GPU).
4. **A larger local model: declined by Akul (2026-12-21).** The GPU has 4 GB and production
   is CPU-only.
5. **More hosted capacity (approved by Akul, 2026-12-21; built).** See the next section.
6. **Distillation: deferred to M6 by Akul.** Fine-tune the 3–4B model on hosted-compiled maps,
   if recall is still short then.

Akul's decisions (2026-12-21): option 3 is approved for M1, after the recordings, measured
before and after on the golden aims, and it also uses the learner's uploads when present.
Option 5 is approved instead of option 4.

### Coverage check, measured (local model, 2026-12-21)

Recording of all 15 golden aims with the coverage step (qwen3 4B, local only; report
`evals/reports/eval-local.json`): 15 ready, mean recall **0.64**, and **0.64 without the
source-added concepts**: the step added nothing. (A first count of 0.733 was wrong: three aims
had compiled without sources, after an OOM kill, a connect timeout and Wikipedia "too busy"
errors hidden in HTTP 200 replies; all fixed and re-recorded, see LESSONS.md and D-024.) The model ran 11 coverage calls and answered `{"additions": []}` every
time; the other 3 aims had no candidate headings left after filtering. This matches the spike
in docs/plans/M1.md: the missed concepts ("base rate", "loop invariant", "price elasticity")
never appear as Wikipedia section headings, so a heading-based list cannot offer them. The step
stays (it costs one call, is best effort, and helps when uploads carry the missing headings);
the gap is the model's own knowledge, so the levers are the hosted tier (option 1/5, measured
below) and seeds (option 2).

### Hosted tier, measured (Groq free tier, 2026-12-21)

`make eval-hosted` (Groq Global ZDR on; report `evals/reports/eval-hosted.json`). The chain was
groq-oss120 → groq-qwen → groq-oss20 → local; Cloudflare had no key.

| | Aims | Mean recall | Median compile |
|---|---|---|---|
| Hosted path (Groq) | 9 | **0.585** | 139 s |
| Local, same 9 aims | 9 | 0.707 | ~15–25 min (GPU) |
| Fell back to local (Groq daily limits at 80%) | 6 | 0.539 | ~15–35 min |
| All 15 | 15 | 0.567 | |

**Result: the 0.90 target is missed on the hosted tier too, and hosted recall is not higher
than local.** Groq ran out after about 9 aims a day (241 calls across the three models; 32
rate-limit replies, 3 strict-schema refusals on gpt-oss-20b), as the limits predicted.

Why: the misses are the same for both models. The drafts follow the structure of the
Wikipedia pages instead of what a learner needs for the aim. newton-2 (0.2) got "Variable mass
systems", "Relativistic momentum" and "Chaos" but not force, acceleration or free-body
diagrams; bayes took "Evolutionary Biology Use" from the stray "Thomas Bayes" page;
supply-demand was given a disambiguation page. A spike on the recorded searches showed the
second page is off-topic for most aims (Thomas Bayes, Binary search tree, Cancer vaccine,
Artificial photosynthesis…) and the top hit is wrong for two (recursion → "Python syntax and
semantics", vaccines → "Cancer vaccine"). Similarity cannot filter the second page (off-topic
ones score 0.82–0.92), but ranking the top 3 by title similarity picks the right page for all
15. So the limiting factor is grounding and the draft prompt, not model size.

Ways to reach the target from here (rule 1), with effort:
- **A. Page choice (D-025):** one Wikipedia page, the best title match among the top 3, never a
  disambiguation page. About 1 hour, plus re-recording (about 6 hours local).
- **B. Draft prompt v2 (D-025):** the model first lists what a course on exactly this aim must
  teach, from its building blocks, and uses the sources to check facts and terms, not as an
  outline (no history, other-field applications or advanced variants unless the aim asks).
  About 1 hour plus the same re-record. Measured first on a 5-aim spike (rule 4).
- **C. More hosted capacity:** Cloudflare's key (Akul) adds about 40 calls a day; it helps
  latency and capacity, not recall, until A and B land.
- **D. Golden-set review (Akul):** the DRAFT essential concepts are strict ("free-body
  diagram", "boundary updates"); the matcher is cosine ≥ 0.82 on labels. Not a way to lower
  the target: listed because the sets are still drafts.

## More hosted capacity (researched 2026-12-21 on each provider's own pages)

Criteria from Akul: a free tier (no card, renewing), structured JSON Schema output, and **no
training on free-tier prompts**. Accepted providers join the chain after Groq and before the
local model, with the same quota rule (stop at 80% of the free limits).

| Provider | Free tier | JSON Schema | Trains on free-tier prompts? | Result |
|---|---|---|---|---|
| Groq (already in) | 10 req/min, 100 req/day per model | strict mode on gpt-oss and qwen3.8 | no; not retained by default, ZDR self-serve | **kept, first** |
| Cloudflare Workers AI | 10,000 neurons/day per account, renewing; 300 req/min for text models | `response_format` `json_schema`; schema-guided, server fails the request if it cannot comply | **no**: "Cloudflare does not use Customer Content processed by Workers AI to train AI models"; zero data retention for standard inference | **added, second** |
| Mistral (La Plateforme, free mode) | free mode exists | strict `json_schema` | **yes by default** ("we may use your data (input and output) to train"); opt-out available | rejected (trains unless opted out) |
| Google Gemini API (unpaid quota) | free quota | yes | **yes** (unpaid services: content used to improve products; human reviewers) | rejected |
| SambaNova Cloud | free tier without a card: gpt-oss-120b 20 req/min, **20 req/day** | `strict: true` is accepted but "has no additional behavioral impact"; best-effort only | DPA says no training on customer personal data | rejected: not strict, 20 requests a day is less than one compile, and its models are "Preview … should not be used in production" |
| Cerebras | none permanent: $5 trial credits, need a payment method, expire in 30 days | strict | — | rejected: not free |
| Cohere | trial keys: 1,000 calls/month | yes | — | rejected: trial keys "are not permitted to be used for production or commercial purposes" |
| GitHub Models | — | — | — | rejected: retired on 2026-07-30 |

Only one new provider meets all three criteria, so one was added, not two. Aggregators
(OpenRouter and similar) were not considered: their data handling depends on the upstream host.

**Cloudflare Workers AI details:**
- Model `@cf/openai/gpt-oss-120b` through LiteLLM's `cloudflare/` provider, which sends an
  OpenAI-style `json_schema` request to `…/accounts/{id}/ai/v1/chat/completions` (checked
  offline by capturing the request). Keys: `CLOUDFLARE_API_KEY` and `CLOUDFLARE_ACCOUNT_ID`;
  the provider is used only when both are set.
- **Strictness caveat:** Cloudflare's docs say "Workers AI can't guarantee that the model
  responds according to the requested JSON Schema" and return an error ("JSON Mode couldn't be
  met") when it cannot. This is weaker than Groq's strict mode. It is safe for SyncBud because
  every reply is validated against the full schema and repaired or retried (D-017), and a
  failure falls through to the local model. It is listed here so Akul can veto it.
- **Quota:** the free limit is 10,000 neurons a day per account, not a request count.
  gpt-oss-120b costs 31,818 neurons per million input tokens and 68,182 per million output
  tokens; a compile call (about 2,500 tokens in, 2,500 out with reasoning) is about 250
  neurons, so the limit is about 40 calls a day (1–2 compiles). The chain records it as
  40 requests a day, cut off at 80% (32). LiteLLM rejects `reasoning_effort` for Cloudflare,
  so the model runs at its default (medium) reasoning.
- Live quality is unverified until Akul adds the keys and runs `make eval-hosted`.

**Sources (official pages, read 2026-12-21):**
- Cloudflare: https://developers.cloudflare.com/workers-ai/platform/data-usage/ ,
  https://developers.cloudflare.com/workers-ai/platform/pricing/ ,
  https://developers.cloudflare.com/workers-ai/platform/limits/ ,
  https://developers.cloudflare.com/workers-ai/features/json-mode/ ,
  https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/ ,
  https://developers.cloudflare.com/workers-ai/models/gpt-oss-120b/
- Mistral: https://help.mistral.ai/en/articles/347617-do-you-use-my-user-data-to-train-your-artificial-intelligence-models ,
  https://docs.mistral.ai/inference/conversations/structured-output/custom
- Google: https://ai.google.dev/gemini-api/terms (section "Unpaid Services")
- SambaNova: https://docs.sambanova.ai/docs/en/models/rate-limits ,
  https://docs.sambanova.ai/docs/en/features/function-calling ,
  https://sambanova.ai/data-processing-agreement-sambanova
- Cerebras: https://inference-docs.cerebras.ai/support/rate-limits ,
  https://inference-docs.cerebras.ai/capabilities/structured-outputs
- Cohere: https://docs.cohere.com/docs/rate-limits , https://cohere.com/pricing
- GitHub Models: https://docs.github.com/github-models
- Groq: https://console.groq.com/docs/your-data (ADR-008)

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
