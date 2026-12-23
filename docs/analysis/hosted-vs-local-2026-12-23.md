# Hosted gpt-oss-120b below local qwen3-4b: pipeline, not model (2026-12-23)

Akul: hosted partial recall (0.644) below local (0.753) suggests a pipeline issue. Checked on
the 7 aims of hosted run 1, both runs replayed from their cassettes (no quota) with a probe
that records every GraphSkeleton draft. Same 7 aims: local mean 0.748, hosted 0.638.

## Per aim (drafts are concept counts per GraphSkeleton draft; 3 drafts asked)
| Aim | Hosted drafts | Local drafts | Hosted kept / clusters | Local kept / clusters | Recall H / L |
| --- | --- | --- | --- | --- | --- |
| bayes | 6, 7, 7 | 9, 8, 9 | 6 / 11 | 7 / 12 | 0.60 / 1.00 |
| binary-search | 8, 7, 7 | 11, 10, 7 | 5 / 14 | (no note) | 0.60 / 0.40 |
| recursion | 9, 7, 7 | 12, 8, 9 | 8 / 11 | 7 / 17 | 0.80 / 0.80 |
| compound-interest | 6, 7, 7 | 11, 8, 10 | 7 / 9 | 9 / 16 | 0.20 / 0.60 |
| quadratics | 7, 7, 7 | 12, 14, 11 | 7 / 10 | 11 / 16 | 1.00 / 1.00 |
| newton-2 | 10, 9 (1 lost) | 8, 10, 11 | 6 / 13 | 9 / 17 | 0.67 / 0.83 |
| supply-demand | 9, 11 (1 lost) | 10, 11, 11 | 7 / 13 | 10 / 13 | 0.60 / 0.60 (H partial) |
| **mean** | **7.6** | **9.9** | | | **0.64 / 0.75** |

## Findings
1. **Reasoning tokens truncate Cloudflare replies.** All 13 invalid hosted replies are
   Cloudflare, and every one stopped at exactly 2,048 completion tokens (the max_tokens of
   GraphSkeleton, ConceptDetails, CodeDraft): truncated JSON, not wrong JSON. Groq: 0 of 117
   invalid. Groq runs `reasoning_effort=low`; LiteLLM rejects that parameter for Cloudflare's
   native API, so Cloudflare runs at its default (medium). For similar output, GraphSkeleton
   used median 2,012 completion tokens on Cloudflare vs 777 on Groq (~700 text tokens each),
   so ~1,300 reasoning tokens vs ~200. Effect: the repair retry then timed out, the local
   fallback is off in strong mode, and the call failed: 2 of 21 drafts lost (newton-2,
   supply-demand), 6 ConceptDetails calls lost (supply-demand partial), 1 CodeDraft.
2. **Draft granularity, the larger effect.** Hosted drafts average 7.6 concepts vs 9.9 local,
   and they are a syllabus outline: basics bundled into one concept ("Key variables:
   principal, rate, time"; "Vector Form and Net Force"; "Prior, Likelihood, and Posterior"),
   slots spent on extensions (continuous compounding, effective annual rate, variable-mass
   systems, momentum form, experimental verification). qwen lists the building blocks one by
   one ("Principal Amount", "Interest Rate", "Force Definition", "Net Force Concept"), which
   is what the golden essentials are. compound-interest: hosted misses principal, interest
   rate, compounding period; newton-2 misses force and net force.
3. **The prompt and consensus are tuned on qwen.** The skeleton prompt asks for "5 to 20
   concepts" and leaves granularity implicit; qwen fills it with atomic concepts, gpt-oss
   stops at ~7 chunky ones. Consensus (2 of 3 drafts) then has fewer, broader clusters, and
   with a lost draft the remaining two must agree exactly. Bundled labels also fail the
   matcher's "label plus only qualifiers" rule.
4. **Reasoning effort on Groq (low)** may contribute to the terse outline; not measured.

## Proposed fixes (in order; cheapest evidence first)
1. Hosted output budget: max_tokens for hosted calls = schema budget + a reasoning allowance
   (2,048 -> 4,096), counted against Groq's 8K TPM per call (D-030 rule kept).
2. Cloudflare via its OpenAI-compatible endpoint (`/ai/v1/chat/completions`, LiteLLM
   `openai/` provider) so `reasoning_effort=low` reaches it; verify with 1 request.
3. A lost draft is retried once before consensus (a 2-draft consensus is a different rule).
4. Skeleton prompt v2, model-neutral: one idea per concept, never "X and Y" or "X: a, b, c"
   labels; name the building blocks (each quantity or term the aim uses) as their own
   concepts; leave out extensions beyond an introductory course unless the aim asks for them.
   Examples generic, never from golden aims (LESSONS: prompt examples leaked). Measured on
   local first (re-record, rule-6 job), then hosted.
5. Only then: reasoning effort low vs medium on Groq (a small A/B, quota permitting), and
   consensus thresholds.
