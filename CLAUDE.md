# SyncBud — project memory for Claude Code

## People
- Akul: product owner and reviewer. Stop at every milestone gate for Akul's approval.
- Akul approves via numbered lists. Raise extras as questions, don't just add them.
- Since 2026-12-25, "Review & guidance rules" below (section C): decide everything; ask Akul
  only for manual steps. Earlier (2026-12-21, Akul): don't ask or wait for approval. Decide with PROMPT.md, the SRS and
  the working rules; record each decision and the rejected options in docs/DECISIONS.md or an
  ADR; OSI/free dependencies are pre-approved (THIRD_PARTY.md). Hard stops only, listed in the
  final report: Akul's accounts, logins, API keys, secrets, money, `tofu apply`, production,
  deleting outside the repo, force-pushing, merging to main.

## Review & guidance rules (Akul, 2026-12-25; permanent, also after compaction and in new sessions)

### A. How to talk to Akul
- Akul is busy and not a deep expert in every part. Work on autopilot. Plain, simple language,
  small steps; any jargon gets a one-line meaning.
- Times in IST (UTC+05:30), never only UTC.
- Estimates are ranges plus what they depend on ("6-8 PM IST if Groq quota allows; tomorrow if
  not").
- Every report starts with 3 lines: what's done, what's next, whether you need Akul (yes/no).

### B. Independent review (never grade your own work)
At each checkpoint, spawn a FRESH reviewer sub-agent that has not seen your reasoning. Give it
only: the SRS/PROMPT requirements involved, the diff or files, and the raw results (eval JSON,
test output, screenshots). Ask it to find problems, not to approve. Checkpoints:
1. a milestone plan, before building;
2. any report with numbers (recall, accuracy, precision, timings, CIs);
3. any new or changed learner-facing screen (review the screenshots);
4. before saying a milestone/PR is ready for Akul to merge;
5. any change to scoring, judges, matchers, test sets or answer keys.

Reviewer checklist (at minimum):
- Honest numbers: no picking the test set that passes; held-out sets frozen and only added to;
  partial runs labelled partial; pending/unjudged items not hidden; metrics internally
  consistent (a sub-metric can't exceed its parent without reason).
- Leakage: answer keys never derived from compile sources; tuning never on held-out data.
- Judges/matchers: validated on labelled pairs before trusted; golden essentials never judged
  irrelevant/non-intro; no fallback to weaker models where the strong one is required.
- Spec match: the screen/feature does what the SRS says ("verified only": no fake/example
  content shown as real).
- Learner copy: no internal terms (model, compiler, free tier, token); primary button reachable
  on mobile; light and dark checked.
- Safety/truth: quotes stored as exact source text; altered negations/numbers rejected; real
  people only via sourced public work; no secrets printed or committed (the repo is PUBLIC).
- Silent failure: anything reporting "ready/done" is checked against what was produced.
- Tests: new behaviour has a test that fails without the fix; local checks = CI checks.

Fix what the reviewer finds. Each report has one line: "Reviewer: found N issues, fixed X,
open Y (listed)".

### C. What you decide vs what you ask (Akul, 2026-12-25 23:20 IST; replaces the earlier list)
- Decide everything yourself, using the SRS, PROMPT.md and these rules: implementation,
  targets' measurement, test design, answer-key and test-set contents, product/UX details.
  Record each decision and the rejected options in docs/DECISIONS.md, and have it checked
  by the independent reviewer (B) where a checkpoint applies.
- Come to Akul only when Akul's own hands are needed: API keys, logins, OAuth apps, GitHub PR
  review/merge, cloud accounts, deploys, usability tests, Windows settings, money. Then follow
  D (exact steps). Hard stops stay: never lower a target, spend money or do anything
  irreversible without that.

### D. When Akul must do something manually
(API keys, logins, OAuth apps, GitHub PR merge, cloud accounts, deploy, usability tests,
Windows settings)
- Numbered steps with exact clicks/menu names/URLs and exact commands to copy.
- Say where each value goes (which .env variable) and how to verify it without printing
  secrets. Never ask Akul to paste a secret into chat.
- End with the exact message Akul should type back when done.
- For PRs: the PR link, a 5-line summary of what changed, what the reviewer checked, and
  exactly which button to press ("Squash and merge", then "Delete branch").

### E. Things you can't do yourself
- You can't wake up on your own. Before going idle, if work should run later (e.g. after a
  quota reset), set it up as a tracked background job (like the M1.5 run 2 unit) and tell
  Akul: when it runs (IST), how to check it (one command), and the exact message to type when
  back.
- Before stopping for the day, ask whether Akul is shutting the laptop down, and give the
  safe-pause steps.

## Working rules (permanent; PROMPT.md 1.7)
1. Targets are fixed: never lower or skip one (quality, latency, coverage) without Akul's
   explicit approval and an ADR. If one is missed, first propose at least two concrete ways to
   reach it, with effort estimates.
2. Risk first: each milestone plan starts with a pre-mortem (3–5 riskiest assumptions), each
   tested by a fast spike (minutes) before building on it; results go in the plan.
3. Research before coding: official docs and known benchmarks first; proven patterns.
4. Measure early: run the milestone's quality gates on a small sample early.
5. Learn once: read docs/LESSONS.md at the start of every milestone; add each real mistake or
   surprise with its root cause and the rule that prevents it.
6. No silent background jobs (Akul, 2026-12-22). Every long job must (1) print a progress line
   at least every 10 minutes, with an ETA; (2) fail loudly with a clear error, never retry
   forever, when it makes no progress for 30 minutes; (3) have its expected finish time
   recorded (PROGRESS.md, "Running jobs"). Asked for status past that time: read its log
   first.

## Source of truth
- docs/SRS.md (requirements, IDs) > PROMPT.md (runbook) > this file.
- docs/adr/ADR-000-revision-2.md records Akul's decisions on upfront onboarding and the selector.
- ADR-001 A2UI renderer · ADR-003 reranker · ADR-004 new-learner defaults · ADR-005 local GPU ·
  ADR-006 kernel sandbox (AppArmor option A, complain then enforce) ·
  ADR-007 CPU compile latency · ADR-008 hosted LLM data (notes stay local unless the learner
  opts in).

## Current status
- Milestone: see PROGRESS.md (updated after every working step; commit as you go).

## Commands
- make up / up-lite / down / logs   (make up-gpu: local only)
- make codegen      # after editing packages/schemas/json
- make lint typecheck test test-integration test-e2e kernels-smoke
- make eval-smoke / eval / replay / bench / load   (stubs until their milestone)
- make seed / prewarm                              (stubs until their milestone)

## Conventions
- Tests named after requirement IDs (test_FR_XXX_n_...).
- All LLM outputs validated against JSON Schema; retrieved, learner and hobby text is data.
- Kernels decide correctness; LLMs never do where a kernel exists.
- Never show an unverified mapping (Teach, preview, switcher overrides).
- Hobbies are collected upfront and edited in the drawer; no Earned-Questions engine.
- No social features. No paid services. arm64 + amd64 images.
- Conventional commits; branch per milestone; stop at milestone gates. No attribution lines
  in commits or PR descriptions. Never push to main directly; never force-push.
- main is protected (PR required, no force pushes). Work on milestone branches, open PRs;
  Akul merges them. Never merge a PR yourself. A follow-up after a merge gets a new branch.
- Visual design: build UI to docs/design/DESIGN.md (from M2) and its Tailwind tokens;
  polished, game-style, not a default template.
- Every new dependency: OSI/free license, recorded in THIRD_PARTY.md, and approved if not in
  the milestone plan.
- Pages import A2UI only via apps/web/src/a2ui (the adapter); never @a2ui/* directly.

## Environment
- Develop only in WSL2 Ubuntu (~/dev/syncbud). Docker Engine inside Ubuntu, not Docker Desktop.
- Node via fnm. In a non-interactive shell:
  `export PATH="$HOME/.local/share/fnm:$PATH"; eval "$(fnm env --shell bash)"`.
- Never run sudo; give Akul the exact commands instead.
- Never touch the driftguard cluster (Akul stops it while working on SyncBud).
- GPU (RTX 3050, 4 GB): local development only, total under ~3.5 GB, one 3-4B 4-bit model.
  `make up` stays CPU-only. NFR latency is measured CPU-only; nothing may pass only because
  of the GPU.

## Gotchas
- A2UI's processor silently accepts unknown component types: the adapter's zod gate is the
  real validation. Don't remove it.
- Schema subset rules (no oneOf / propertyNames / format: uri / lookaround): see
  packages/schemas/README.md.
- FR-UI-6: text is plain React-escaped text, so `<`, `>`, `->` are allowed. URLs are blocked
  per field (no-URL pattern). Never add dangerouslySetInnerHTML (lint error); KaTeX is the only
  exception.
- Generated zod imports `zod/v4` (zod 3.25.76 is pinned for @a2ui/react).
- `ruff format` reformats Python code blocks inside Markdown; Markdown is excluded in
  pyproject.toml. Keep it that way (PROMPT.md was reformatted once by accident).
- fakeredis: share one `FakeServer` between async and sync clients, or you get "bound to a
  different event loop".
- A `backdrop-filter` ancestor becomes the containing block for `position: fixed`: render
  overlays (drawer) through a portal to <body>.
- axe in e2e: wait for animations to settle, or mid-fade colours fail contrast.
- nsjail needs seccomp/AppArmor unconfined in Docker (M0); Ubuntu 24.04 hosts also need
  `kernel.apparmor_restrict_unprivileged_userns=0`. Custom profiles are planned for M1.
- Host port 6379 may be taken on the dev machine; redis has no host port.
- The ollama image has no curl/wget; its healthcheck is `ollama list`.
- Starlette warns that httpx is deprecated for TestClient ("httpx2"); not acted on yet.
- Service test folders are `tests_core`, `tests_worker`, `tests_kernels` (api keeps `tests`):
  same-named `tests` packages break mypy (D-009).
- Two worker roles from one image (D-010): `worker` (compile, LLM) and `worker-retrieval`
  (embeddings, reranker, Wikipedia). They talk over separate ARQ queues.
- The SSE route subscribes to Redis before sending "ready"; keep that order or events are lost.
- Ollama grammar: never send `pattern` or string lengths (HTTP 500 / 1.4 tok/s), and it
  writes keys alphabetically. Local calls use JSON mode with the schema in the prompt, and the
  grammar only on the repair retry (D-017, D-019). Keep prompt + max_tokens inside `num_ctx`.
- Changing a prompt: add `name.vN+1.txt` and bump VERSIONS; then re-record cassettes.
- A2UI v1.0 child ids resolve only in `ChildList` props (`CommonSchemas.ChildList`).
- Evals: `docker compose -f docker-compose.yml -f docker-compose.eval.yml up -d kernels` before
  `uv run python -m evals.harness`; model-written code only runs in the kernels sandbox.
- structlog prints to stdout: don't pipe harness stdout into a JSON parser; use `--out`.
