# ADR-008: What learner data may go to a hosted LLM

- Status: **Accepted** (Akul's decision, 2026-12-21)
- Date: 2026-12-21
- Context links: SRS FR-AIM-1, NFR-PRIV-2 (added by this ADR), C-5; ADR-002 (hosted tier for
  compilation); D-019.

## Context

ADR-002 sends aim compilation to an optional free hosted tier (Groq) when a key is set, with
the local model as the degraded fallback. The compiler's prompts after grounding carry
retrieved passages. When the learner uploaded notes, some of those passages are excerpts of
the notes, and concept summaries are derived from them.

Groq's documentation says inference data is not retained by default. It may log inputs and
outputs for up to 30 days, but only to troubleshoot reliability problems or investigate
abuse. Zero Data Retention (ZDR) is self-serve under Settings → Data Controls and turns that
logging off. Source: https://console.groq.com/docs/your-data (checked 2026-12-21).

## Decision

1. **Default: uploaded notes stay local.** Only the aim text and Wikipedia passages may be
   sent to a hosted model.
2. **Per-learner opt-in, off by default:** "Use my uploaded notes with the online AI for
   better results". Only when it is on may upload excerpts (and text derived from them) go to
   the hosted model. Stored as `users.hosted_notes_opt_in` (migration 0003), changed with
   `PATCH /v1/me/settings`, returned by `GET /v1/me`.
3. **The upload UI shows a one-line notice**: "Your notes stay inside SyncBud unless you turn on
   the setting below" (D-116; first "read only by SyncBud's own model", a term learners
   should not meet), with the toggle under it.
4. **Enforcement in the compiler:**
   - When an aim has uploads and the learner has not opted in, every LLM call after grounding
     is local-only (`allow_hosted=False`).
   - The two gates before grounding (safety, aim type) see only the aim text and may use the
     hosted tier.
   - The worker reads the setting at compile time (`run_compile`), so a change applies to the
     next compile.
5. **Caching is unaffected:** maps compiled with uploads were already never cached or shared
   between learners (FR-AIM-5).
6. **Operations:** enable Zero Data Retention in the Groq console before adding the key
   (docs/demos/M1-deploy-steps.md, step 6a).
7. **Every hosted provider (added 2026-12-21):** the same rules apply to each provider in the
   ADR-002 chain, including Cloudflare Workers AI (no training, zero data retention). A
   provider joins the chain only if its free tier does not train on prompts.

## Alternatives rejected

- **Send only the Wikipedia passages to the hosted model and drop the notes from its
  prompts.** Rejected: the learner added notes so that they shape the map. Also, concept
  summaries written from the notes would still carry their content into later hosted calls.
- **One global operator switch instead of a per-learner setting.** Rejected: consent belongs
  to the person whose notes they are.
- **Ask on every upload.** Rejected: repeated prompts get clicked through. A standing setting
  with a visible notice is clearer and can be changed at any time.

## Consequences

- Aims compiled from notes are local-only by default, so they get the degraded local quality
  (ADR-002) unless the learner opts in.
- Tests: `test_ADR_008_*` in the compiler, worker, API and Postgres integration suites, and
  the web composer tests.
