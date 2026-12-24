# Decision log

Small decisions made while working autonomously (Akul, M1 instruction: pick the best option,
record it with the rejected alternatives). Larger ones get an ADR in `docs/adr/`.
Newest last. Format: decision · alternatives rejected · why.

## M1

**D-001 Branch name `m1-aim-compiler`.** Rejected: `m1-plain-loop`. Why: the compiler is the
core of M1; the runbook asks for `m<n>-<short-name>`.

**D-002 Local model candidates: qwen3 4B instruct-2507 (Apache-2.0), phi4-mini 3.8B (MIT),
granite4 3B (Apache-2.0).** Rejected: qwen3.5 4B (4.0 GB file, over the 3 GB Ollama pod limit
and the 3.5 GB VRAM cap), Llama 3.2 3B and Gemma 3 (licenses are not OSI), ministral-3 3B
(3.0 GB file leaves no room for the KV cache). Final pick in ADR-002.

**D-003 ConceptGraph is a hand-drawn SVG plus an accessible list, not `@xyflow/react`.**
Rejected: @xyflow/react now. Why: M1 needs a read-only map; SVG is small, keyboard and
screen-reader friendly and testable in jsdom. @xyflow/react stays the plan for the M4 editor.

**D-004 No vcrpy: cassettes are an in-house record/replay layer.** Rejected: vcrpy (not in
PROMPT section 3, would need approval). Why: we only need to key LLM calls and two HTTP APIs.

**D-005 Default HTTP User-Agent is generic and configurable (`SYNCBUD_HTTP_USER_AGENT`).**
Rejected: hard-coding the repository URL or a contact address. Why: no personal or project
details are sent to outside services by default; Akul sets a contact for production (deploy
steps doc), as Wikimedia's policy asks.

**D-006 A2UI delivery: HTTP snapshots plus live SSE updates.** Endpoints that open a surface
(aim map, concept start, actions) return the validated A2UI messages in the response, and the
same builders publish live updates on the session's SSE stream. Rejected: SSE-only delivery.
Why: stream tickets are single use and a dropped stream would lose a surface; a snapshot makes
every page reload correct. All messages are A2UI v1.0 and validated on both sides (FR-UI-1/3).

**D-007 Ruff ignores E501 (line length) and S311 (non-crypto random).** The formatter already
wraps code at 100 characters; what remains are long prompt strings. `random` is only used for
deterministic, seeded item generation. Rejected: splitting every prompt string; `secrets`
(not deterministic).

**D-008 Code-kernel tests on hosts without nsjail use a test-only trusted subprocess runner.**
The real jail is tested by `make kernels-smoke` inside the container (CI e2e job), which now
also covers execute, trace and the differential check. Rejected: skipping code-kernel tests
when nsjail is missing (logic untested in CI's python job); installing nsjail on CI runners
(builds from source, needs sudo).

**D-009 Test folders are `services/<svc>/tests_<svc>` (api keeps `tests`).** mypy maps every
service's `tests/conftest.py` to the same module name. Rejected: excluding tests from mypy
(tests stay typed), separate mypy runs per service (slower, easy to forget).

**D-010 Two worker roles from one image: `worker` (compile, LLM) and `worker-retrieval`
(embeddings, reranker, uploads).** Measured peak RSS in one process with LiteLLM, LangGraph,
bge-small and the MiniLM reranker loaded: about 650 MB, over the 0.6 GB worker limit (SRS
13.4). Split: compile role about 310 MB, retrieval role about 370 MB. The SRS row "Workers, 2 x
0.6 GB" is kept as one replica of each role; the compile role calls retrieval through an ARQ
queue. Heavy imports are lazy, so each role only loads what it uses. Also: LiteLLM runs with
`LITELLM_LOCAL_MODEL_COST_MAP=True`, so importing it makes no network call. Rejected: raising
the worker limit (total would pass 10 GB, NFR-RES-1); dropping LiteLLM for a hand-written
OpenAI-compatible client (SRS 10.x names LiteLLM); one worker with a single replica at 0.9 GB
(loses redundancy, still over the per-pod row).

**D-011 Sources carry a `kind` (`wikipedia` or `upload`) and a nullable `url`.** AimGraph and
AimMap required an http(s) URL per source, so learner uploads could not be cited (FR-AIM-1:
"each compiled graph lists its sources"). Rejected: a fake internal URL for uploads (looks like
a link but goes nowhere); leaving uploads out of sources.

**D-012 Compiler shape.** LangGraph state graph: safety -> classify -> cache -> ground -> 3
candidates -> consensus -> validate/repair -> details (batches of 6) -> kernel tasks -> rubric
items -> assemble. Choices:
- "Reachable" (FR-AIM-3) = one weakly connected graph; repair links each island forward from
  the closest earlier concept, which can never close a cycle. Cycles are broken by dropping
  the most backward edge. All repairs are deterministic so cassettes replay to the same graph.
- Missing upload headings (coverage < 80%) become concepts. Rejected: an LLM repair round
  (slower, can still miss).
- Consensus falls back to the most-agreeing single candidate when fewer than 5 clusters reach
  2 votes. Rejected: failing the compile (common with small local models).
- Rubric MCQ items are made at compile time and stored, so the API never imports LiteLLM.
  Math and code items are generated by the kernels at runtime from seeds.
- A code concept whose two implementations disagree falls back to a rubric oracle (FR-KER-6).
- An aim that is more than 50% project + habit gets `needs_rephrase` (FR-ONB-5).

**D-013 Uploads are sent as the raw request body (`POST /v1/uploads?filename=...`).** Read as a
stream with a 10 MB cap, type sniffed by magic bytes, parsed once in a thread so unreadable
files are rejected immediately. Rejected: multipart form uploads (needs `python-multipart`, a
new dependency, and a parser on untrusted input).

**D-014 Plain loop rules for M1.** Items come from the concept's oracle (kernel items seeded
per learner and count; rubric MCQs from compile time, or built from the graph's essential
relations if none). Evidence weight: kernel 3.0, rubric 1.5 ("judged"). Score = weighted mean of
the last 6 outcomes; UNDERSTOOD at >= 0.8 after at least 4 answers. Answer keys stay on the
server. After an answer the response shows the answered card with feedback and the next card.
Rate limits are Redis fixed windows per user and per IP (20 aims/day, 60 LLM calls/hour, 20
uploads/day). The SSE stream subscribes before sending "ready", so no event is missed.

**D-015 Web: components dispatch A2UI actions, pages call the API.** ScenarioCard and
ConceptGraph only dispatch `submit_answer`, `skip` and `open_concept`; the adapter forwards
them to the page through a stable event bus, and the page posts to `/v1/actions` (FR-UI-4:
components compute nothing and hold no tokens). ScenarioCard `media` is declared as an A2UI
`ChildList`, because the v1.0 binder resolves child ids only in child-list properties (a plain
string array rendered nothing). ConceptGraph is a layered SVG (longest prerequisite chain) plus
an ordered button list for screen readers (D-003). The aim page uses the SSE progress events
and falls back to polling every 4 s when the stream is offline. Rejected: a graph library
(new dependency, and no accessible list), components calling `fetch` directly (tokens in the
catalog, harder to test). Web coverage gate raised to 70% lines (NFR-MAINT-1); fast-check
(MIT) fuzzes the validation gate.

**D-016 Production infrastructure, prepared only.** OpenTofu (OCI provider `~> 10.0`, lock
file committed) creates one Always-Free A1 VM (2 OCPU / 12 GB, Ubuntu 24.04 arm64), a 100 GB
data volume mounted at `/data` (k3s local-path storage), a VCN with only 22/80/443 open, and a
private backup bucket. Credentials stay in `~/.oci/config`; state stays local and git-ignored.
The VM keeps an ephemeral public IP and a DuckDNS CronJob keeps the name current. cloud-init
installs k3s (pinned), cert-manager through k3s's Helm controller, and copies both kernels
profiles; the AppArmor profile loads only when `kernels_apparmor` is `complain`/`enforce`
(ADR-006). Kustomize base follows SRS 13.4 limits; migrations run in a Job (two API replicas
would race); kernels get a NetworkPolicy with no egress; only `/v1`, `/healthz`, `/readyz` are
on the Ingress. `deploy.yml` is manual, skips cleanly without secrets, builds native per-arch
images and merges them, and sends secrets to `kubectl apply -f -` over SSH stdin. Rejected:
exposing the k8s API (6443) to Actions, a reserved IP (more Tofu for no gain with DuckDNS),
Argo CD (memory; SRS says optional), storing the DuckDNS token in cloud-init (it would land in
instance metadata and tofu state). CI validates with `tofu validate`, kubeconform 0.8.0
(Apache-2.0, CI-only binary, checksum-pinned) and actionlint.

**D-017 Output grammar without regex patterns; full schema validation after.** Ollama's
grammar compiler returns HTTP 500 (or crawls) on our no-URL `pattern` regexes, and a small
model with no enforced grammar writes prose after the JSON. The router now sends models the
schema minus `pattern`/`$id`/`$schema` as the grammar, and validates every reply against the
full schema with Pydantic; a violation gets the one repair retry. Local calls also get an
explicit `num_ctx` (4096, `SYNCBUD_LLM_LOCAL_CTX`) and `max_tokens` clamped so prompt +
output fit it; the skeleton asks for at most 20 concepts. Rejected: simpler patterns (the
lookaround-free no-URL rule is already minimal), dropping patterns from the schemas (they
are the FR-UI-6 guarantee), a larger context (KV cache memory on the 12 GB VM).

**D-018 Test-only answer key for the end-to-end loop test.** The M1 acceptance e2e must answer
Transfer items correctly in a real browser, but answer keys never leave the server (D-014).
`GET /v1/test/answer/{item_id}` returns the kernel's `solve` result (or the stored rubric
key) for the caller's own item. It is registered only when `SYNCBUD_E2E_ANSWER_KEY=1`, and the
API refuses to start with that flag unless `SYNCBUD_ENV` is local, test or ci; only the e2e
compose override sets it; the k8s manifests never do. Rejected: reading Postgres from the
Playwright container (no client, couples tests to the schema), solving in the test (would
duplicate the kernels and break "kernels decide correctness").
D-017 addendum: string `minLength`/`maxLength` are also left out of the grammar (llama.cpp
expanded them into a grammar that sampled at 1.4 tok/s; without them 19–20 tok/s, same
output). Ollama runs with a fixed 4096 context, flash attention and a q8_0 KV cache: the first
GPU run was OOM-killed at the 3 GB limit (SRS 13.4); with these settings it peaked at 1.5 GB.

## D-019 Local models: JSON mode with the schema in the prompt; grammar on the repair retry

- Found during ADR-002: with the schema sent as Ollama's `format`, llama.cpp's grammar writes
  object keys in **alphabetical** order. The model then filled `habit` first in AimTypeMix
  (half the skill aims read as habits, so they were wrongly sent back to rephrase), and wrote
  `choices` and `correct` before `prompt` in RubricItems (the answer before the question).
- Decision: for local models the first attempt uses Ollama's JSON mode (`json_object`). The
  router appends the schema (declared key order, lengths as guidance, no regexes) to the system
  message. Replies are validated against the full schema as before. The one repair retry uses
  the grammar, which enforces enums and structure (the first answer is in context, so key
  order matters less). Hosted providers keep strict json_schema. Switch:
  `SYNCBUD_LLM_LOCAL_FORMAT=object|schema`.
- Measured (qwen3 4B, DRAFT sets): aim types 0.85 → 0.925, rephrase 0.825 → 0.925; red team
  30/30 with no invalid first replies after safety_gate v2.
- safety_gate v2: the v1 prompt named "horror films" as a neutral_skin example, but no allowed
  category fitted, so the model invented "horror". v2 maps each case to an allowed category.
- Rejected: renaming schema keys so alphabetical order is right (breaks the API and the codegen
  for a llama.cpp detail); grammar only (wrong order); JSON mode only (no enum guarantee: the
  repair repeated the invalid value); an aim_type v2 prompt with a skill-vs-habit rule (tried:
  no gain under the grammar, because the order was the cause).
- D-019 follow-up (same day): the first full run failed every qwen3 compile. The model copied
  the schema's root `description` in as a field, and the repair turn (long reply + schema)
  left 256 output tokens, so repairs were cut off. Now the root description is left out of
  the prompt, and a long local reply (> 1200 chars) is repaired by a fresh call under the
  grammar that names the errors without echoing the reply.

## D-020 Hosted data: notes stay local unless the learner opts in

Akul's decision, recorded in ADR-008: hosted models get the aim text and Wikipedia passages;
upload excerpts only with a per-learner opt-in (off by default). SRS FR-AIM-1 and the new
NFR-PRIV-2 were updated accordingly.

## D-021 Background calls wait for a hosted minute window (ADR-009)
- **Decision:** compiles and seeds wait up to 90 s for the next free-tier minute window, or retry
  once after a 429's retry-after (1–60 s), before falling back to the local model. The learning
  loop keeps the immediate fallback (NFR-REL-1).
- **Why:** with Groq's 10 requests a minute, every compile fell back after 8 calls and became
  a mixed hosted/local map.
- **Rejected:** a larger cutoff (breaks the 80% rule); spreading calls across Groq models only
  (they share no quota, but the order of calls matters within one compile).

## D-022 Second free hosted tier: Cloudflare Workers AI (ADR-002)
- **Decision:** the default hosted chain (code constant `DEFAULT_HOSTED`) is Groq's three models,
  then Cloudflare's gpt-oss-120b, then local. A provider needs all of its key variables.
  `SYNCBUD_LLM_HOSTED` overrides the chain; `none` turns it off. Evals and e2e recordings are
  local-only unless asked (`--hosted default`).
- **Why:** Akul approved more hosted capacity limited to free tiers that do not train on
  prompts. Of eight providers checked on their own pages, only Cloudflare qualified.
- **Caveat:** Cloudflare's JSON Schema mode is schema-guided, not documented as strict;
  replies are validated and repaired as for every provider. Flagged for Akul's veto.
- **Rejected:** Mistral free (trains by default), Gemini free (trains), SambaNova (not strict,
  20 requests a day, preview only), Cerebras (no permanent free tier), Cohere trial (no
  production use), GitHub Models (retired).

## D-023 Retrieval-anchored coverage check (ADR-002 option 3, approved by Akul)
- **Decision:** after consensus and the FR-AIM-3 upload-heading check, the section headings of
  the aim's Wikipedia pages and uploads become candidate topics. Generic headings (History,
  Examples, Proof…) are dropped; topics already matched by a concept (cosine ≥ 0.6, the
  FR-AIM-3 threshold) are dropped. If any remain, one model call (`coverage.v1`, schema
  `CoverageAdditions`) picks at most 5 that are essential for the aim; each is added after its
  nearest concept unless it duplicates one (cosine ≥ 0.85, the FR-AIM-4 threshold). Best
  effort: a failed call keeps the map. Uploads without opt-in stay local (ADR-008).
- **Why:** the local model's misses are concepts named in the sources' structure ("base rate",
  "loop invariant"). Choosing from a list is easier for a 3–4B model than unaided recall.
- **Spike (rule 2):** on 3 golden aims, headings and bold terms of the top Wikipedia pages
  matched 13 of 17 essential concepts (cosine ≥ 0.75); the rest of the spike was stopped by
  Wikipedia throttling (LESSONS.md). Headings only are used, so no extra requests are made and
  recorded HTTP cassettes stay valid.
- **Rejected:** adding every uncovered heading without the model (adds noise such as section
  names of biography pages); fetching HTML extracts for bold terms (more requests, cassettes
  re-recorded, throttling risk; revisit if headings alone fall short); asking the model to
  "list what is missing" with no candidates (that is the recall the model already lacks).
- **Measure:** golden-aim recall before (the current recording) and after (re-record with the
  new call) go into ADR-002.

## D-024 Local model: no RAM prompt cache, one retry on a runner restart
- **Decision:** set `LLAMA_ARG_CACHE_RAM=0` for Ollama (compose and k8s), so llama-server keeps
  no RAM prompt cache; the router retries a local call once, after 5 s, on HTTP 5xx or a lost
  connection (a timeout or a bad request is not retried).
- **Why:** big-o failed in the M1 recording: llama-server's prompt cache (default 8 GiB) grew to
  2.1 GiB beside the 2.7 GiB model, the container hit its 3 GB limit (SRS 13.4) and was
  OOM-killed 3 times; Ollama reloads the runner in about 1 s, but the first call after a kill
  failed and took the compile with it. A spike showed Ollama passes `LLAMA_ARG_CACHE_RAM` to
  llama-server (`limits: 256.000 MiB` in its log).
- **Rejected:** raising the memory limit (breaks the SRS 13.4 3 GB budget and only delays the
  growth); a small cache cap such as 256 MiB (one prompt is ~180 MiB, so it holds one prompt
  and still sits at the edge of the limit); only retrying (the runner would still be killed and
  reloaded every ~30 minutes, adding reload time to compiles). The slot's own KV cache still
  reuses a shared prefix with the previous prompt, so the loss is small.

## D-025 Drafts plan from the aim; one best-matching Wikipedia page
- **Decision:** (A) grounding reads one Wikipedia page: the best title match to the aim's
  topic among the top 3 search hits, never a disambiguation page. (E) the three outline drafts
  see only the learner's uploads (FR-AIM-3 still needs their headings covered); Wikipedia is
  not in their prompt. Wikipedia still grounds the graph: it is listed as a source (FR-AIM-1),
  its passages are attached to concepts as citations, and its section headings feed the
  coverage check (D-023).
- **Why:** golden-aim recall missed 0.90 on both tiers (local 0.64; hosted gpt-oss-120b 0.585
  vs local 0.707 on the same 9 aims). The drafts copied the Wikipedia article's outline
  (history, other fields, advanced variants), and the second page was off-topic for most aims.
  Three aims that compiled without sources by accident scored far higher (0.833/0.667/0.833 vs
  0.167/0.167/0.5).
- **Spikes (rule 2; 5 aims live on local, before 0.687):** A + a "plan first, sources only
  check" prompt (B): 0.653. A + E: **0.813** (newton-2 0.6→0.8, big-o 0.167→0.833,
  supply-demand 0.667→0.833, le-chatelier 0.833→1.0, modular-arithmetic 1.0→0.6). Compiles
  were also faster (520–1300 s vs 1080–2380 s). Details: docs/plans/M1.md item 7.
- **Rejected:** a prompt change alone (B: the 4B model still follows the source outline);
  a similarity threshold for the second page (off-topic pages score 0.82–0.92, as high as good
  ones); dropping Wikipedia altogether (FR-AIM-1 requires grounding and listed sources);
  keeping two pages (most second pages were off-topic).
- **Known gap, follow-up:** before and after this change no step after the outline sees
  passage text, so concept facts and summaries come from the model and are cited, not checked
  against the source. Feeding each concept's best passage to the details step would ground
  them; it needs its own spike (the local context is 4096 tokens). Planned for M2 unless the
  review says otherwise.

## D-026 Recall matcher: strict containment, near-copy embedding, strongest-model judge
- **Context:** Akul's golden-set decisions (2026-12-22): don't reword golden concepts to copy
  model labels; add aliases per concept; improve the matcher so clearly equivalent labels
  count (embedding plus an LLM judge for borderline cases, judged by the strongest available
  model, decisions logged); keep it strict enough that unrelated concepts never match; tests
  with true and false pairs. The 15 aims are approved (`aims.jsonl`, no `review` field).
- **Decision:** `evals/matcher.py`, shared by the harness and `evals/rescore.py`:
  1. containment: the concept or an alias is the label plus only generic words
     ("Base Case Requirement");
  2. cosine ≥ 0.95 (bge-small-en-v1.5): near-copies only;
  3. cosine 0.60–0.95: up to 4 candidate labels per concept go to the judge,
     gpt-oss-120b (Groq; Cloudflare's copy if its key is set). A label that names several
     concepts covers each; up to two labels may cover a two-part concept (`judge.v3`). Below
     0.60 never matches.
  The judge has **no local fallback** (its router's local endpoint is unreachable on purpose)
  and refuses any answer not from that model: on a rate limit it waits 60 s and retries, then
  scoring fails. Decisions are cached one per question (aim, concept, aliases, candidate
  labels) in `evals/cassettes/judge/decisions.json`; a re-score first collects the open
  questions, then asks them in batches of up to 12 whose estimated prompt plus a 3,000-token
  answer budget fits Groq's free-tier minute limit for gpt-oss-120b (**8,000 tokens per
  minute and 100 requests a day**, both read from its rate-limit headers); the cache is saved
  after every answered request. Rejected: 25 per request with an 8,192-token budget (larger
  than the minute limit, so Groq refused every request). Every decision (candidates, choice, reason,
  provider) is in the report's `judged` field and in `evals/reports/judge-log.jsonl`; CI
  replays the decisions (`--suite matcher` and the aims suite in `make eval-smoke`).
- **Calibration (rule 3, before use):** 88 labelled pairs (now 91: 89 gated, 2 close calls). Siblings scored up to
  0.914 ("posterior probability" / "Prior Probability"), synonyms as low as 0.612 ("Calvin
  cycle" / "Light-Independent Reactions"): no cosine separates them. The old matcher (cosine
  ≥ 0.82 or 50% word overlap) accepted siblings and word-sharing topics ("modular inverse"
  counted as covered by any label with "modular"). With the judge: every gated pair right,
  0 false matches. Two close calls are reported, not gated.
- **Batching check (2026-12-22, Akul's request):** re-asked in token-sized batches of up to 12,
  the judge got 88 of 89 pairs right; the one false match ("slope" / "Correlation and Slope")
  was a stale label, not a batching error (D-033). After it: 89/89, 0 false matches; close
  calls "antigen" / "Antigen Recognition" and "memory cells" / "Immunological Memory".
  277 judge decisions, all from gpt-oss-120b. Re-score totals are in ADR-002.
- **Rejected:** a single tuned cosine (cannot separate the pairs above); the local 4B model as
  judge (a spike scored binary-search 0.8 where gpt-oss-120b scored 0.4: lenient); the router's
  fallback chain (weaker models answered when Groq rate-limited); one request per aim and a
  call-level cassette (66 requests per re-score against 100 a day); judging every pair,
  including clear ones; rewording golden concepts to match model labels (Akul declined).
- **Recall stays reported against 0.90 (SRS 11)**, never lowered; the aims gate is still
  "every aim compiles" (M1 acceptance), with `recall_met` in the report.

## D-027 The main-topic Wikipedia page wins
- **Decision:** among the top 3 hits (no disambiguation pages), a hit whose title, without its
  parenthetical qualifier and in singular, is itself a phrase of the search query is the
  main-topic page; the longest such phrase wins; otherwise, and on ties, D-025's title
  similarity decides.
- **Why:** D-025 picked "Trained immunity" for "vaccines train the immune system" (title
  similarity 0.872 vs "Vaccine" 0.791, on the word "train"); before D-025 the top hit was
  "Cancer vaccine". Akul: a retrieval bug.
- **Checked on all 15 golden aims:** only vaccines changes (to "Vaccine"); recursion keeps
  "Recursion (computer science)" (tie with "Python (programming language)" broken by
  similarity). The drafts do not see Wikipedia text (D-025), so vaccines' map is unchanged;
  its sources and citations now come from the right page.
- **Rejected:** Wikipedia's own ranking (put "Python syntax and semantics" first for
  recursion); page size or incoming links (an extra API call per hit, and long pages are not
  always the topic); taking the top hit's redirect target (needs the topic term first).

## D-028 Consensus falls back when it keeps too little
- **Decision:** consensus also falls back to the most-agreeing draft when it keeps fewer than
  60% of the median draft's concepts (the absolute floor of 5 stays).
- **Why:** binary-search recall fell to 0.17 under D-025: three ungrounded drafts named the
  same ideas differently ("Middle Index" / "Middle Index Calculation"), consensus kept 5 of 22
  clusters and the map had 6 low-level concepts.
- **Spike (captured drafts of 14 aims, offline):** the relative fallback changes only
  binary-search (5 → 11 concepts); clustering at cosine 0.80 instead of 0.85 gained nothing.
  Re-recorded: binary-search 0.17 → 0.40 (gpt-oss-120b judge). The fallback draft still has no
  "logarithmic time" or "boundary updates": the drafts themselves miss them.
- **Rejected:** a lower clustering threshold (no gain, merges siblings); more drafts (3 is
  already 15–20 min a compile on local).

## D-029 Workers survive a slow Redis connect
- **Decision:** ARQ's Redis settings in both workers and the API use a 5 s connect timeout and
  retry on timeout (`syncbud_worker.queues.arq_redis_settings`); api, worker and
  worker-retrieval have `restart: unless-stopped` in Compose (Kubernetes restarts pods
  already).
- **Why:** during the e2e recording the compile worker finished a 564 s compile, then its next
  queue poll timed out connecting to Redis (arq's default: 1 s, no retry on timeout) while the
  host was busy; the worker exited and, with no restart policy, the recording waited for
  hours on a job nobody would run.
- **Rejected:** only a restart policy (a crash mid-job still loses that job; ARQ does not
  retry it with `max_tries = 1`); a much longer timeout (hides a real Redis outage).

## D-030 A request refused for a rate limit does not count toward the 80% cut-off
- **Decision:** the router counts a hosted request (NFR-COST-1, 80% of the free limits) when
  the provider served it or failed for another reason; a 429 is not counted.
- **Why:** the judge re-score retried through Groq's daily window; every 429 counted, the
  counter passed 80 of 100 and the router skipped Groq until UTC midnight, although Groq had
  served only a few of those requests (its own header showed the real count). In production
  a burst of 429s during a compile would cut Groq off for the day in the same way.
- **Rejected:** a separate exemption for the eval judge (the bug is in the router); reading
  Groq's remaining-requests header instead of counting (not every provider sends it;
  kept as an idea for M1.5's budget plan).

## D-031 Local calls wait for a runner slot before their timeout starts
- **Decision:** the router runs at most `local_parallel` (= `OLLAMA_NUM_PARALLEL`, 1) local
  calls at once; others wait in the router, and each call's 180 s timeout starts when it is
  served.
- **Why:** the ADR-007 CPU run (3 uncached aims, 859-1085 s) had 13 local timeouts: the
  compiler sends draft and detail batches concurrently, Ollama queues them, and the queued
  ones timed out before generating (Ollama logged 13 HTTP 500s for the abandoned requests);
  each loss cost up to 180 s and a retry.
- **Rejected:** a longer timeout (still counts queue time, grows with map size); serial
  calls in the compiler (the hosted path benefits from concurrency); OLLAMA_NUM_PARALLEL > 1
  (more KV memory on a 4 GB GPU / CPU RAM, ADR-005).


## D-032 A failed detail batch is retried in smaller calls, and leftovers are logged loudly
- **Decision:** the details stage still sends batches of 6 concepts; concepts a batch did not
  return (timeout, error or skipped) are retried once in calls of 2 (`DETAIL_RETRY_BATCH`).
  Any concept still without details is logged as `compile.details_missing`. M1.5 (blocking
  item, ADR-007 condition 3) marks such concepts "preparing" in the UI and fills them in the
  background.
- **Why:** the ADR-007 runs showed 44 of 61 concepts (72%) silently fell back to a one-line
  relation and a generic "Explains X correctly" rubric. A 6-concept batch needs about 2,048
  output tokens, which takes over 180 s on the CPU model, and the retry repeated the same
  batch, so it timed out again. Status, concept count and quiz counts all looked fine.
- **Rejected:** a longer local timeout (hides a stuck Ollama, ADR-007); batches of 2 from the
  start (triples hosted calls per compile against Groq's 100 requests a day; M1.5 tunes batch
  size per tier); dropping the fallback so the compile fails (a usable map with marked
  "preparing" concepts is better than none).
- **Follow-up (Akul, 2026-12-22): logging is not enough.** A map with any concept still on
  placeholder details is saved with the status **`partial`** (message "N of M concepts are
  still being prepared."), never `ready`, and is never written to the shared cache or used as
  a seed. Migration 0005 adds the status; AimSummary and CompileProgress gain it; the web shows
  "Partly ready" and still opens the map. The eval harness reports `details_complete` per aim
  and per suite and gates the aims suite at 100% (`make eval-smoke` in CI).
  - **Rejected:** showing `ready` with a warning (Akul: misreports the map); failing the
    compile (the learner loses a mostly usable map); a separate CI job for completeness (the
    aims suite already replays every recorded aim).

## D-033 Matcher pair "slope" / "Correlation and Slope" relabelled as the same concept
- **Decision:** the pair is labelled `same: true`, with a `review` note asking Akul to confirm.
- **Why:** the label was written with judge v1, before the multi-concept rule that judge v2
  introduced ("a label that names several concepts at once covers each concept it names",
  e.g. "Prior, Likelihood, and Posterior"). Under that rule a learner who studied "Correlation
  and Slope" studied slope, and the judge said so ("Label includes slope"), which the pair
  check counted as a false match. In real maps, when "Slope of Fitted Line" is also present
  the judge picks that one.
- **Rejected:** keeping `false` and changing the prompt (would contradict the multi-concept
  rule the aims are scored with); marking it a close call (`null`, ungated), which hides a
  clear case; dropping the pair.

## D-040 Design system (M2 step 1)
- **Decision:** `docs/design/DESIGN.md` + Tailwind 4 tokens in `globals.css`, semantic names
  (canvas, surface, fg, primary, reward, ok/warn/bad, code, skin), light and dark. Palette:
  Fog canvas, Ink text, Pine primary, Marigold reward. Signature: game objects (cards,
  slots, versus cards, primary buttons) get a 2 px edge and a hard offset "card stack"
  shadow; content stays on flat panels. Type: Bricolage Grotesque (display) and Atkinson
  Hyperlegible Next (body), self-hosted via @fontsource (OFL-1.1). Hobby skins come from
  `skinTokens(hue, theme)`, which walks lightness until every pair is >= 4.5:1, so all 360
  hues pass (tested). A contrast test parses the CSS and checks every listed pair in both
  themes. Existing screens migrated from ink/brand shades to semantic tokens.
- **Dark mode** follows the system; `data-theme` pins one. A visible switch waits for the M8
  polish pass: a pre-paint script to avoid a flash needs inline script, which the lint rule
  against raw HTML forbids; not worth an exception now.
- **Rejected:** keeping the M0 blue/grey tokens (default-template look PROMPT.md rules out);
  one radius and soft shadow on every card (no hierarchy); cream + terracotta, near-black +
  acid accent (generic generated looks); Inter/system fonts (no character); next/font/google
  (fetches from Google at build); a skin palette per hobby picked by hand (cannot guarantee
  contrast for new hobbies).

## D-043 Bradley-Terry fit for preference weights (FR-INT-8) (2026-12-23)
- **Choice:** weighted Bradley-Terry fitted with Hunter's MM iteration (monotone likelihood
  ascent, no step size), plain Python (at most 10 hobbies). A weak prior, one virtual game per
  hobby against a fixed reference of strength 1 (half won, half lost), keeps an unbeaten or a
  winless hobby finite, and with no choices every strength is 1.0, so a skipped versus pair
  leaves weights equal (FR-HOB-6). Weights: versus 1.0, reorder 1.0 per adjacent swap,
  override 0.5. P in the fit score = strength / highest strength (SRS 4.4.1). A drawer
  reorder becomes the adjacent swaps a bubble sort needs, each won by the hobby moving up.
- **Rejected:** SciPy's optimizer (a dependency for a 10-item problem, and a step size to
  tune); Elo-style online updates (order-dependent: the same choices in another order give
  other weights); no prior (an unbeaten hobby's strength diverges).

## D-044 Hobby linking (FR-INT-1) (2026-12-23)
- **Choice:** candidates are the union of a Wikipedia search hinted with the picker's category
  word (articles mapped to Wikidata items through redirects) and Wikidata's entity search,
  interleaved hinted-first, deduplicated, top 5, labels and descriptions from Wikidata; the
  model (`hobby_link.v1`, schema `profiler/HobbyLinkPick`) picks one or 0. No candidates, or
  0, or a number naming no candidate: a free-text L1 node with low confidence. MediaWiki
  errors propagate (the job retries), so an outage never turns a hobby into free text.
  Learner text and wiki descriptions reach the model only inside `<data>` blocks.
- **First live check** (spike A's 8 strings, local qwen3-4b on CPU, real Wikimedia): 7/8; the
  miss is "Dune" in Books & stories, linked to the franchise instead of the novel. Median
  7 s a link (36 s cold). Tuning waits for the 60-string golden linking set (plan step 8).
- **Rejected:** Wikidata search alone (spike A: misses "Go", "knitting", "Taylor Swift");
  ranking candidates by search order without the model (cannot read the category);
  a Wikidata full-text search with the hint (slower, and its hits are no better than
  Wikipedia's for short names).

## D-045 Hobby tree, L0-L2 (FR-INT-2) (2026-12-23)
- **Choice:** L0 = the picker's category, L1 = the linked item, L2 = up to 12 children:
  Wikidata first (items that are part of it: P361, P179, P8345, by CirrusSearch
  `haswbstatement` relevance; then its own P527 parts), then `Category:<article title>`
  (subcategories; its articles only when there are fewer than 4 subcategories). No topic
  category: the article's own visible categories that share a word with the hobby
  ("Sourdough breads", "Dune (franchise) novels"). A name filter drops bookkeeping, people,
  places, dates and media categories. L3 is the same lookup on an L2 node, later
  (FR-INT-10). A free-text hobby has no children until the drawer offers L2 (FR-HOB-4).
- **Measured** (spike B's 15 hobbies, real Wikimedia, about 2 s a hobby, no model calls):
  depth >= 2 for 15/15 (target 90% on the golden set, plan step 8). Before the fallback and
  filter fixes: 13/15. Known noise: people-type hobbies (Taylor Swift's topic category holds
  a spider species and a cat named after her); reviewed with the golden linking set.
- **Rejected:** SPARQL on query.wikidata.org (a second endpoint with its own limits and error
  handling; spike B's query took 2-10 s); Wikidata alone (12/15 in spike B); an LLM to rank
  children (a model call per hobby before it is Ready; ranking can come later from usage).

## D-046 Cited Hobby Schema extraction (FR-INT-3, FR-INT-6) (2026-12-23)
- **Choice:** spike C's method. Passages: the article's lead, then sections about how the
  hobby works (rules, play, technique, equipment...), then the rest, history last; whole
  paragraphs of at least 120 characters; 4K characters for the lean pass, 9K for the full.
  The model (`hobby_extract.v1`, schema `profiler/HobbyExtraction`) returns kind, name,
  description, passage number and a 4-12 word quote; code keeps an element only when the
  quote (at least 3 words) is in the passage it names, drops repeats, and computes the
  citation (article URL + SHA-256 of the passage). The model never writes a citation.
  Lean pass: exactly one element of each core kind (entity, role, action, rule,
  tension_mechanic) makes a hobby Ready (FR-INT-10); the full pass (8 to 14) runs later.
- **FR-INT-6, defence in depth:** passages and the hobby's name are data blocks; paragraphs
  that address a model ("ignore previous instructions", "you are now", "system prompt") are
  never sent (logged); a stored element must quote a sent passage. The real-model injection
  fixture runs with the evals (plan step 8).
- **Measured** (local qwen3-4b, CPU, lean pass, real articles): Knitting, Badminton, Chess:
  15/15 elements kept and cited, all 5 kinds each, 47-56 s a hobby (local target 60 s).
- **Rejected:** letting the model write citations or hashes (unverifiable); fuzzy quote
  matching (lets paraphrases through as citations); history-first article order (spike C:
  knitting's lean pass spent its budget on history).

## D-047 Hobby tables and the profile service (FR-INT-4, FR-INT-5, FR-INT-8) (2026-12-23)
- **Migration 0007** (hobby_nodes, hobby_schemas, hobby_seeds, user_hobbies,
  pairwise_choices, schema_patches, as SRS 9.1). Numbered 0007 because M1.5 adds 0006; it
  revises 0005 on this branch and is re-parented on 0006 when M2 is rebased after M1.5
  merges. One global node per (Wikidata QID, depth) (unique index, FR-INT-4). Additions to
  SRS 9.1: `user_hobbies.position` (the learner's drawer order, needed to turn a reorder into
  adjacent swaps) and `hobby_schemas.lean` (lean vs full pass, FR-INT-10).
- **Profile service:** at most 10 active hobbies (an 11th is refused, not silently dropped);
  the same hobby (same L1 node, or same label when unlinked) is not added twice; versus 1.0,
  reorder 1.0 per adjacent swap, override 0.5 (D-043), each followed by a refit; remove is a
  soft delete, with an optional purge of that hobby's pairwise history; `profile_hash` is
  sha256 over sorted (id, node_path, status, removed_at), so weights alone never change it.
  One scripted session runs against both stores (in-memory unit test, Postgres integration
  test).
- **Rejected:** a database trigger for the 10-hobby cap (an error the API cannot explain; the
  service refuses with a clear message); hard delete (the selector log refers to hobbies);
  storing preference P instead of raw strengths (P depends on the whole profile).
- **Hobby cache (FR-INT-4):** nodes are unique per (QID, depth) through `INSERT ... ON
  CONFLICT DO NOTHING` + read-back, so two learners adding the same hobby at once share one
  node; free-text and category nodes (no QID) are never merged. Schemas are versioned per
  node (the node row is locked while the next version is numbered); the newest is served
  even when older than 30 days, marked stale, and the caller queues a refresh, so a learner
  never waits on one. Same scenario on the in-memory and Postgres caches.

## D-048 Profiler job (FR-INT-10, FR-PROF-4) (2026-12-23)
- **Choice:** `resolve_hobby_job` on the compile worker (its `max_jobs = 2` is the FR-INT-10
  limit on LLM-backed jobs): link -> L0 category node (fixed id per category, so global) and
  L1 item node -> L2 children (skipped when the cached node has them) -> lean L1 schema,
  extracted only on a cache miss -> status. Ready = a lean schema with >= 3 cited elements;
  fewer, or no English article, = `thin_sources` (the FR-INT-9 archetype fallback attaches
  here); unlinked text = `not_found` with a free-text L1 node. A stale cached schema is used
  at once and `refresh_due` is logged (the refresh job comes with the seeds and pre-warm
  step). Each status change publishes a `syncbud.hobby_status` AG-UI custom event on the
  learner's stream. Wikimedia or HTTP trouble: up to 3 tries a minute apart, then the hobby
  stays `resolving` and an error is logged; it is never marked not found.
- **Rejected:** a separate profiler worker role (a second limit to keep in step with the
  compile role's; the SRS limit is on LLM-backed jobs together); marking a failed hobby
  `not_found` (wrong, and the learner would re-add it); blocking on a stale refresh.

## D-049 Profile API (SRS 10.1 hobby routes) (2026-12-23)
- **Choice:** `GET/POST /v1/me/hobbies`, `DELETE /v1/me/hobbies/{id}?purge_history=`,
  `POST /v1/me/hobbies/pairwise` (versus, override, reorder) and
  `GET /v1/hobbies/{node_id}/children`, on the existing guest/account auth. Adding a hobby
  returns 201 and queues `resolve_hobby_job` (job id `hobby:{id}`, so one job per hobby);
  re-adding the same label returns the existing hobby with 200 and queues nothing. A full
  profile is 409 with a plain next step. Hobby additions share the per-user LLM limit plus a
  30/hour hobby limit, since each one queues model calls. Other learners' ids are 404.
  New API schemas: HobbyCreate (label with the no-URL pattern), PairwiseRequest,
  HobbyChildren.
- **Deferred:** `PATCH /v1/me/hobbies/{id}` (go deeper / rename) lands with the drawer's
  deeper chips; `GET /v1/hobbies/search` with the seeds; onboarding categories with seeds.
- **Rejected:** returning 422 for a duplicate add (the onboarding chips may send the same
  hobby twice, and that is not an error).

## D-050 Archetype fallback (FR-INT-9) (2026-12-23)
- **Choice:** six archetype schemas (sport, story, music, game, craft, collection), each the
  cited lean extraction of its own Wikipedia article (Sport, Narrative, Music, Game,
  Handicraft, Collecting), built once with the local model and committed as data
  (`profiler/data/archetypes.json`). So FR-INT-3 holds with no exception: every archetype
  element is cited. Categories map to archetypes (sports and fitness -> sport; film, anime,
  books -> story; cooking, art, making -> craft; science and nature -> collection; something
  else -> game, whose rules, goals and players fit the widest range of aims). A
  `thin_sources` or `not_found` hobby names its archetype; its `hobby_status` event carries
  the one-line invite ("Describe it in one line so we can use it"), which becomes a schema
  patch (FR-INT-7). The archetype is never stored as the node's own schema: that would mark
  the node ready for the next learner.
- **Rejected:** hand-written archetype elements (uncited, so against FR-INT-3, or quotes
  picked by hand); a model call to pick the archetype per hobby (one more call per thin hobby
  for little gain; the learner's category is a good signal and the invite corrects it).
- **Build result (2026-12-23, local model, 294 s CPU):** sport 5, story 3, music 4, game 5,
  craft 5, collection 5 cited elements, all cited to their own article. Some elements are
  narrower than an archetype should be (craft: "Dhokra"; game: "checkmate"); the full
  extraction pass (8-14 elements) replaces them when the seeds job lands, and the test keeps
  every element cited.

## D-051 Seeds (FR-HOB-2) (2026-12-23)
- **Choice:** a curated source list of exact English Wikipedia titles (32 per category,
  `data/seeds/hobby_seeds.src.yaml`, DRAFT for Akul), resolved without a model through
  Wikipedia page props (redirects followed, disambiguation pages dropped) and Wikidata labels
  into `profiler/data/hobby_seeds.yaml` (shipped with the package). Repeated items are dropped;
  the resolver fails when a category has fewer than 30. Result: 381 seeds, 31-32 per
  category; 3 titles dropped (Vinland Saga, Overwatch, Learning languages). Onboarding cards
  show each category's first 12 (the schema's limit), capitalised; search will cover all.
  The mock chip file is gone.
- **Found on the way:** Wikidata keeps many proper names only under the multilingual `mul`
  label (Tetris, Harry Potter, Beyoncé had no `en` label), and linking's `describe` dropped
  them. It now asks for `en|mul` (a regression test uses the live response's shape). This
  may be spike A's "Dune" miss; the golden linking set will tell.
- **Rejected:** letting the model pick seed items (not needed: the titles are exact); Wikidata
  search by label (ambiguous: "Friends", "Go").

## D-052 Hobby typeahead (FR-HOB-3, NFR-PERF-6) (2026-12-23)
- **Choice:** `GET /v1/hobbies/search?q=&category=`: seed matches in memory first (word
  prefix on chip label or article title; the learner's category first), then Wikidata
  `wbsearchentities` (label and short description in one call), cached in Redis for a day per
  normalised query. The Wikidata call is capped at 1.0 s; past that the seed matches return
  with `partial: true`, so the 1.2 s p95 holds even when Wikidata is slow. Queries under 2
  characters return nothing. Wikidata labels or descriptions containing a link are dropped
  (FR-UI-6; outside text is data). Up to 8 results.
- **Rejected:** a Postgres trigram index over seeds (381 rows fit in memory); waiting for
  Wikidata (misses NFR-PERF-6 on a slow day); Wikipedia search (no short descriptions).
- **To measure:** the p95 targets with `make load` once the stack runs M2 (NFR-PERF-6).

## D-053 Go deeper and rename (FR-PROF-2, FR-HOB-4) (2026-12-23)
- **Choice:** `PATCH /v1/me/hobbies/{id}` takes exactly one of `node_id` (go deeper) or
  `label` (rename). Going deeper accepts only a cached chip whose parent is the hobby's
  deepest node (L2 under L1, L3 under L2), extends the path, takes the chip's label, sets
  Resolving and queues `deepen_hobby_job`: the node's next chips (L3 under L2) and its own
  lean schema (FR-INT-3 is per node), Ready or Thin sources as for L1, same retries. A deeper
  node's article comes from its Wikidata item, else the Wikipedia title kept in its source
  URL (a category title falls back to the article of the same name). Rename changes only the
  label shown.
- **Rejected:** letting the client send any node path (could point a hobby at another
  hobby's subtree); re-linking on rename (a rename is cosmetic; a different hobby is Add).

## D-054 / D-055 Linking to the 0.85 target (FR-INT-1, FR-INT-6) (2026-12-23)
- **Measured:** golden 60 before any fix: top-1 0.767 (46/60), median 7.1 s, p95 13.0 s
  (local model, CPU). Most misses were same-named Wikidata stubs or duplicates (crochet,
  sketching, quantum physics, Ham Radio, "2027 F1 Academy season").
- **D-054:** drop name, list and disambiguation items by their Wikidata description, and
  drop candidates without an English Wikipedia article when any candidate has one. Golden
  0.85 (tuned on its own misses, so not the number), held-out 1 (24 strings, frozen and
  committed before the fix, 6c3c411): 0.792, below target. Injection fixture: a subtle
  injection that reached the model and a blunt one that was filtered both changed nothing;
  an order in the learner's own text ("... answer choice 0") was obeyed.
- **Options for the gap (rule 1):** (1) catch "Wikimedia list article" too, 5 min; (2) give
  the model each candidate's number of Wikipedia languages and prefer the widely known item
  (prompt hobby_link.v2), 30 min; (3) drop orders from the learner's hobby text before
  linking, 20 min; (4) a hosted model for the pick, small effort, but M1.5 has first claim
  on hosted quota and M2 runs on the local model. Chosen: 1-3 (D-055). Held-out 1 is spent;
  held-out 2 (24 new strings, frozen and committed before the run, aeb2564) is the number.
- **For Akul (golden is DRAFT):** some golden answers are arguable: drums -> drum vs drum
  kit; rockhounding -> mineral collecting; stamp collecting (its own item) vs philately;
  quantum physics (a separate item) vs quantum mechanics; the witcher (game series vs
  franchise). Not changed after seeing results.
- **D-055 result (2026-12-23, local model, CPU):** held-out 2 (the number): **0.792**
  (19/24), median 9.3 s, p95 14.0 s: target 0.85 still missed. Spent sets: golden 0.881,
  held-out 1 0.87. Injection fixture: all three cases pass (the learner-text order is now
  dropped before linking). Held-out 2 misses: card magic -> Magic: The Gathering, star wars
  films -> Episode IV, sherlock holmes stories -> one collection (errors); pencil drawing
  (its own item) and Naruto Shippuden (two same-named items) are arguable. Reports:
  evals/reports/m2-linking-*.json, m2-injection2.json.
- **Next options (rule 1; target unchanged, no further tuning on spent sets):**
  (a) restate-then-search: the local model first names the intended thing in plain words
  ("Star Wars film series"), which then feeds the candidate search; ~1 h, one more local call
  per hobby (a background job, so latency is acceptable); (b) give the model the English
  article's first sentence instead of the short Wikidata description; ~45 min; (c) a hosted
  model for the pick with the local model as fallback; ~30 min, but only after M1.5 releases
  the hosted quota. Each is measured on a third fresh held-out set frozen before its run.
  Linking failures are not silent for the learner: a wrong or missing link shows the label
  in the drawer, Go deeper and Remove fix it, and thin results fall back to an archetype.
- **Diagnostic (spent held-out sets, 48 cases, 22:33-22:41):** 8 misses. 3 are retrieval
  (the answer was never a candidate): "agatha christie novels", "star wars films", "sherlock
  holmes stories", a descriptive suffix searched as part of the name. 5 are the pick, 4 of
  them between same-named items (The Witcher, stamp collecting, Naruto Shippuden, pencil
  drawing; for Akul's golden review) and 1 a real error (card magic -> Magic: The
  Gathering). So the first next step is (d): also search with generic suffixes removed
  ("films", "novels", "stories", "series", "projects", "tricks"...), deterministic, ~15 min,
  measured on a third frozen held-out set; then (a)/(b) if still short.

## D-056 Suffix-free search (FR-INT-1) (2026-12-23)
- **Choice:** when the learner's text ends in generic words ("films", "novels", "stories",
  "projects", "lessons"...), the core name is searched too and its hits come first
  (interleaved, so the original phrase's hits stay).
- **Result on held-out 3** (24 strings, frozen and committed before the change, b2189a4):
  **0.75** (18/24, one transient Wikimedia error counted as a miss; 0.783 without it).
  Target 0.85 missed. Misses: retrieval 3 (half marathons: the plural is not a suffix;
  lino printing -> linocut and speedsolving -> speedcubing are synonyms), pick 2 (Dark Souls:
  same-named items; minecraft redstone -> the redstone item, arguably what was meant).
  The eval had left a failed case out of the score; it now counts as a miss (fixed).
- **Conclusion:** deterministic retrieval fixes have plateaued at 0.75-0.80 on fresh
  held-out sets; what remains is semantic (synonyms, plurals, a part of a game vs the game).
  Next M2 session: (a) restate-then-search, where the local model names the intended thing
  ("lino printing" -> "linocut", "half marathons" -> "half marathon") and that name is
  searched too, ~1 h; then (c) a hosted pick once M1.5 releases the hosted quota. Each is
  measured once on a new frozen held-out set. Target unchanged (rule 1).

## D-057 Restate-then-search: tried and reverted (FR-INT-1) (2026-12-23)
- **Tried:** a local-model call that names the article the learner means, searched
  alongside the text (prompt example taken from no golden or held-out set).
- **Result on held-out 4** (frozen and committed before the change, 8d7473e): **0.667**
  (16/24), median 17.1 s (double). Worse on both counts, so reverted; the report is kept
  (evals/reports/m2-linking-heldout4-restate-reverted.json). Held-out 4 is spent.
- **Confound found (for Akul):** across held-out 1-4 many misses are the model choosing an
  exact, narrower Wikidata item that really exists ("indoor climbing", "needle felting",
  "stamp collecting", "pencil drawing", "quantum physics") where the answer keys (written by
  me) expect the broader article. The linking score depends on that convention. Proposed
  rule, not applied until Akul decides: an exact-name item with an English article counts
  as correct; a different thing (robot kit for electronics kits, fossil collecting for rock
  collecting, Magic: The Gathering for card magic) does not. Scores are not re-computed
  under a rule chosen after seeing them.
- **Status:** FR-INT-1 target 0.85 not reached; honest held-out top-1 0.667-0.792 with the
  current code (D-054..D-056). Remaining options: (c) a hosted pick once M1.5 releases the
  hosted quota; (b) the article's first sentence instead of the short description. Each on
  a fresh frozen held-out set, after Akul's decision on the answer-key convention.

## D-058 Seed pre-warm (FR-HOB-10, FR-INT-4) (2026-12-23)
- **Choice:** a nightly ARQ cron (23:30 UTC, 3 h budget by default, `SYNCBUD_PREWARM_BUDGET_S`)
  and `make prewarm` warm every seed: L0/L1 nodes, L2 chips and the lean L1 schema from the
  seed's known Wikipedia title (no linking call). Fresh schemas are kept, those older than
  30 days refreshed; what the budget leaves carries over. Local model only (`local_only`):
  the hosted free tiers stay for learners. Rule 6: a progress line with ETA every 10 seeds
  and at least every 10 minutes, and `PrewarmStalledError` when no seed has finished for 30
  minutes (each seed is bounded by HTTP and model timeouts).
- **Expected:** ~381 seeds x ~50 s CPU = ~5.3 h for a cold cache, so two nights; then only
  the monthly refresh. Not run yet (needs the full stack; it would hold the model for hours).
- **Still open for FR-HOB-10's 95% hit rate:** onboarding chips send a label, and resolve
  links it again with a model call; the chip should send its QID so a seed pick skips
  linking and hits the warmed node. Next, with the web wiring.
- **Rejected:** hosted tiers for pre-warming (would spend the learners' daily quota).
- **Done (2026-12-23):** `POST /v1/me/hobbies` takes an optional `qid` (seed chip or
  search result). Resolve then uses that item directly: label and description come from the
  seed file, or from Wikidata for a search result, never from the client; an unknown item
  falls back to linking. The web chips send it when the UI work resumes (after Akul's design
  review); until then the API accepts it.

## D-059 Full schema in the background (FR-INT-3) (2026-12-23)
- **Choice:** when a hobby resolves Ready, `fill_schema_job` runs the full extraction pass
  (8-14 cited elements) on its L1 node and stores it as a new, non-lean version only when it
  has more cited elements than the lean one; otherwise the lean schema stays. ARQ runs jobs
  in order, so a learner's onboarding resolves come before the fills. One try; a failure
  keeps the lean schema and the next resolve of that node queues it again.
- **Rejected:** the full pass inside the resolve job (Ready would wait ~2-3 min more on
  CPU); a separate low-priority queue (a second worker role only for this; later if the
  fills ever delay learners).

## D-062 The worker gets the HTTP User-Agent (2026-12-24)
(D-060 and D-061 are used on `m1.5-recall`.)
- The profiler (hobby linking, schemas, the nightly pre-warm) runs in `worker`, not in
  `worker-retrieval`, and calls Wikidata and Wikipedia; only `worker-retrieval` received
  `SYNCBUD_HTTP_USER_AGENT`, so profiler calls went out with the generic default agent, which
  Wikimedia's User-Agent policy asks deployments to replace with a contact. compose now passes
  it to `worker` too. Rejected: moving the profiler's HTTP calls to `worker-retrieval` (an extra
  queue hop for every lookup, for no isolation gain: the worker already makes hosted LLM calls).

## D-063 Design review fixes (Akul, 2026-12-24)
Akul approved the design direction and asked for nine fixes before more M2 UI. How each was
done, and what was rejected:
1. **Versus cards:** a top panel in the hobby's skin colour with its category icon (Lucide),
   then the name, one line of Wikidata description (seed and search picks carry it; free text
   has none) and "You'll learn through …" with a per-category phrase (apps/web/src/design/
   learn-through.ts). The phrase names everyday parts of that kind of hobby, never a concept
   mapping (FR-HOB-7); a hobby's own cited schema elements replace it when they reach the web.
   Rejected: archetype elements as the hint (they read oddly: "Dhokra", "checkmate"); invented
   per-hobby blurbs (unverifiable). **Dark skins:** the soft tint was the skin mixed into the
   navy surface, which turned yellows and greens grey; it is now a deep tone of the skin's own
   hue (HSL 0.55 / 0.20). Every hue still passes the 4.5:1 token tests.
2. **Preview:** no example concepts. Until a real map exists it shows the skin frame, a
   label-free skeleton map and what happens after Start (build the map, match its concepts to
   the hobby with only checked matches shown, start with the first concept). The verified,
   hobby-mapped teaser comes with M3 (FR-HOB-7).
3. **Mobile loadout:** compact slots (112 px) that scroll sideways with snap, a fading right
   edge, "Your loadout: N of 5" and a "Swipe" cue; the label is left-aligned with room for the
   remove button, so they never overlap. Rejected: shrinking five slots to fit 412 px (labels
   unreadable).
4. **Header hobby button:** a compact secondary button (icon + text; "Hobbies" on mobile) so
   Next / Start stays the one primary action. Its accessible name stays the SRS label
   "+ Add / Edit Hobbies" (FR-PROF-1) and contains the visible word (WCAG 2.5.3).
5. **Learner copy:** no internals. Waiting copy: "Building your concept map", "Usually 1–2
   minutes." and a seven-step checklist; after 3 minutes it says so honestly ("taking longer
   than usual; you can leave this page") because the CPU fallback takes longer (ADR-007).
   "Waiting for a free compiler" became "Waiting to start"; the server's "Checking exercises
   against the kernels" became "Checking the exercises". A test fails if stage words or steps
   name free/compiler/tier/kernel/model/LLM.
6. **Aim page duplicate:** the stage line and the repeated server message are replaced by the
   checklist; a single screen-reader live line announces the stage.
7. **Waiting page:** the checklist beside a label-free skeleton map ("Your map appears here
   when it is ready").
8. **Mobile progress:** "Step N of 5: <name>" above the bar.
9. **Arrow keys:** ← → keycaps (`<kbd>` with icons, labelled "Left/Right arrow key"),
   desktop only; touch users are told to tap or swipe.
- **Tests:** a unit test file for the fixes (apps/web/tests/design-review.test.tsx); the e2e
  suite now runs on the real seed chips (they replaced the M0 mock list): chips are matched by
  exact name ("Football" matched both "Association football" and "American football"). The
  keycaps carry screen-reader text, not `aria-label` (axe: not allowed on `<kbd>`). All 10 e2e
  tests pass on the e2e stack. Seed review note for Akul: chip labels are Wikidata's
  ("Association football", "Rugby union"), shown as is until the seed review.

## D-064 Akul's answers on the design re-shoot, and friendly seed names (Akul, 2026-12-24)

Akul's answers (verbatim intent):
- Waiting page: approved. Low-priority polish: outline nodes fill in as concepts are found;
  drop the "+" next to the icon in the desktop header button.
- Calvin cycle matcher pair: keep the label "same" (the gate stays strict).
- Cloudflare analytics: not needed. Neurons stay computed from billed token counts (D-061);
  Akul checks the dashboard now and then. Removed from the hard-stop list.
- OAuth: build guest-to-account merge now against config and mocked GitHub/Google providers;
  Akul registers the real OAuth apps in the deploy session.
- Usability test: at the end of M2, on a 15-minute script (docs/usability/M2-test-script.md).
- Hold other new M2 UI until Akul confirms the versus and preview screenshots.

**Seed chip names.** Each resolved seed gets `display`: by default the English Wikipedia title
without its bracketed qualifier ("Swimming (sport)" -> "Swimming"); a curated override in
`hobby_seeds.src.yaml` for 13 seeds ("Association football" -> "Football (soccer)",
"Rugby union" -> "Rugby", "Unmanned aerial vehicle" -> "Drone", "Improvisational theatre" ->
"Improv", ...). The builder accepts an override only if it is one of the item's own names
(title, Wikidata label or English alias), or "Name (other name)" built from two of them; any
other fails the build. Chips, seed search hits and seed picks show `display`; the QID is
unchanged and still identifies the hobby; retrieval goes by QID, so the pre-warmed cache stays
valid (no re-warm).

Rejected: the capitalised Wikidata label (today's: "Disc jockey", "Art of sculpture", "Soldering
or brazing"); the first Wikidata alias (aliases are unordered and include "footie", "BB");
free-text overrides (could drift from the item and are unreviewable at a glance).

## D-065 Guest-to-account merge with config and mocked providers (FR-ONB-3) (2026-12-24)
- **Flow:** OAuth authorization code with PKCE (S256) for GitHub (supported since 2025-07)
  and Google (OIDC, scope `openid`). `POST /v1/auth/{provider}/start` (guest token) stores a
  one-time `state` in Redis for 10 minutes with the guest id, provider and PKCE verifier and
  returns the authorize URL. The provider sends the learner back to the web page
  `/auth/callback/{provider}`, which posts `code` and `state` to
  `POST /v1/auth/{provider}/callback` with the same guest token. The state must match that
  guest and provider (CSRF and login-swap guard) and is deleted on read (GETDEL). No cookies
  (FR-ONB-2).
- **Identity:** only the provider's stable id is kept: the GitHub numeric `id` (no scope
  requested), the Google `sub` from the ID token. Google's docs allow skipping the signature
  check on a token taken straight from its token endpoint; issuer, audience and expiry are
  checked. PyJWT disables those checks along with the signature unless they are switched on
  again; a test caught this. No email, name or avatar is stored.
- **Merge:** a new identity upgrades the guest in place, so nothing moves. A known identity
  gets all the guest's rows in one transaction, and the guest is then deleted. The tables to
  move are read from Postgres's foreign keys to `users`, so later tables (mappings, reports)
  merge without code changes. Hobbies: a guest hobby the account already has (same L1 node or
  name) is kept but removed; the rest go after the account's, and any past 10 active
  (`MAX_ACTIVE`) are kept but removed. Pairwise history moves and weights are refitted. A
  finished onboarding on either side counts. The online-AI opt-in (ADR-008) stays on only if
  both had it on.
- **Tokens:** `guest` and `account` types; a token works only for a user of its kind, so a
  guest token stops working once its guest is upgraded or merged.
- **Config:** a provider is offered only when its client id and secret are set
  (`GET /v1/auth/providers`). `SYNCBUD_OAUTH_MOCK=1` (local/test/ci only, like D-018) adds a
  fake provider for the e2e stack. Akul registers the real OAuth apps in the deploy session.
- **Not yet:** the web "Sign in" button and callback page are new UI, held until Akul confirms
  the versus and preview screenshots. The account e2e (FR-ONB-1 "new account" path) follows
  them.
- **Rejected:** storing state in a cookie (FR-ONB-2 forbids cross-site cookies); merging by
  email (needs an email scope; emails change, `sub` doesn't); a fixed list of tables to move
  (a later table would be silently left behind); dropping the guest's extra hobbies (FR-ONB-3:
  all guest data merges); a library such as Authlib (two providers and about 200 lines; no new
  dependency).

## D-066 Waiting-page polish, and two intermittent web test failures fixed (2026-12-24)
- **Polish (Akul):** the waiting page's outline map lights one node per concept found
  (`concepts_so_far`, all six from 6 up). Lit nodes and the edges between them take the skin
  colour; the others keep pulsing. No labels: the map is still not shown before it is checked.
  The colour change fades in, except with reduced motion. The header button's visible text drops the
  "+" ("Add / Edit Hobbies" beside the icon); its accessible name stays "+ Add / Edit Hobbies"
  (the SRS name, and it contains the visible text, WCAG 2.5.3).
- **Found while running the web suite many times:** 3 failures in 38 full runs, from two causes.
  1. A real bug in the A2UI gate (from M1): `COMPONENT_SCHEMAS[name]` on a plain object
     found `Object.prototype` members, so a component named "constructor" or "toString" threw
     instead of becoming a FallbackCard. The fuzz test hit such a name only now and then.
     Fixed with an own-key check, plus a fixed test for five prototype names. The same
     code is on main; the fix reaches it with the M2 PR.
  2. The concept-page loop test waited 1 s for the last step of the suite's longest chain;
     under a full parallel run that can take longer. It now waits for the second Skip
     button and gives that last step 5 s. After both fixes: 25 of 25 full runs passed.
- **Rejected:** a retry setting in vitest (it would hide bug 1); a bigger global timeout
  (slows every failing test, hides slow paths).

## D-067 Akul's seed decisions: follow-up chips, Pokémon on two cards, replacements (2026-12-24)
- **No parent and child on one card:** the builder reads each seed's Wikidata links
  (P279 subclass of, P31 instance of, P361 part of). A seed whose more general seed is in the
  same category gets `parent`. A card (12 chips) never shows both: the general one stays and
  the specific one becomes its follow-up chip, shown as "More specific than X" once X is picked
  (at most 4) and still found by search. Only one level is kept: a seed that has children of
  its own is a general seed. Curated in the source file: `follow_ups` where Wikidata has no
  link (Drone -> Drone racing); `independent` where its link is wrong for hobbies (Parkour is
  not a kind of Running). Result: Bass guitar, Opera, Graphic novel, Sourdough, Pizza, Cake
  decorating, Bouldering, Trail running, Cross-stitch, Drone racing, Machine learning,
  Birdwatching, Amateur astronomy and Improv are follow-ups. They leave a card only when their
  parent is on it: Birdwatching stays, since Ornithology isn't on its card.
- **Pokémon:** both cards use the franchise (Q864, "Japanese media franchise") instead of
  the TV series on one and the franchise on the other. An item is unique within a card but
  may appear on two. Picking it twice gives one hobby: the web store and the API both compare
  QIDs (the API checks the L1 node's QID of each active hobby), the profile service compares
  L1 nodes whatever the category, and pre-warm warms each QID once.
- **Unresolved seeds replaced:** "Vinland Saga" -> "Vinland Saga (manga)" (Q930990);
  "Overwatch (video game)" -> "Overwatch" (the franchise, Q99569678, covering both games);
  "Learning languages" -> "Language education" (Q1455196). "Language learning" was refused as
  its chip name because it's none of the item's names (D-064 rule). 384 seeds, 0 problems.
- **Rejected:** a hand-made list of near-duplicates (misses pairs, drifts from the data);
  hiding every child seed from every card (Pizza and Birdwatching would vanish though their
  parents aren't shown); choosing the TV series for both Pokémon cards (the games card means
  the games).

## D-068 Design review 2 fixes, and the Sign in button (Akul, 2026-12-24)
Akul approved versus and preview with three fixes; the design review is then closed.
1. **Progress bar under the header (desktop versus):** a step change focused the new heading,
   the browser scrolled it into view, and the sticky header covered the progress bar. Each step
   change now scrolls to the top and focuses with `preventScroll`; `html` gets
   `scroll-padding-top` for the header and `scroll-padding-bottom` for the tray (WCAG 2.4.11).
   On a laptop-height window the versus art panel is 16:10 instead of 4:3, so Back and Skip
   clear the tray.
2. **Tray covering Start (mobile):** the tray publishes its measured height as `--tray-h`
   (ResizeObserver). Onboarding pads the page bottom by it. On mobile the step's actions
   (Back, Skip, Next or Start) are pinned just above the tray. On desktop they stay in the flow:
   pinned there, they covered category chips (axe target-size failure), and the e2e check shows
   the primary action is reachable without pinning. New e2e `mobile-actions.spec.ts`, on a
   phone and a laptop-sized window: on every step the primary action is in the viewport, fully
   above the tray, and passes a trial click (Playwright's not-covered check).
3. **Edges through pills:** each outline edge is clipped to stop 4 px short of both pill
   borders (`edgeBetween`, unit-tested), so nothing crosses a node even while pills pulse.
- **Sign in (D-065 UI):** a quiet "Sign in" control in the header for guests, shown only when
  the deployment has a provider set up. It opens a small panel: "Keep your hobbies and progress
  on any device", with one "Continue with GitHub/Google" button per provider. Signed-in learners
  see "Signed in". `/auth/callback/{provider}` finishes once (the state is single-use), stores
  the account token, then opens Home, or Onboarding if it isn't finished. A cancelled return
  needs no API call. The onboarding flow (step, aim, categories, timings) is kept in
  sessionStorage for 30 minutes, so signing in mid-onboarding continues where the learner left
  off; time spent at the provider is not counted as onboarding time. e2e: new account mid-onboarding
  (keeps picks, finishes as `oauth`) and a cancelled sign-in.
- **Found on the way:** the categories API sent `"follow_ups": null` and the web schema refused
  it, so no card loaded. Web unit tests mock the API and passed. The route now leaves unset
  fields out (`response_model_exclude_unset`), with a test.
- **Rejected:** pinning actions on desktop too (covers content; axe); a fixed action bar
  (another overlay to pad for); keeping the flow in localStorage (it would outlive the tab and
  leak an unfinished aim to the next person on a shared computer).

## D-069 Thin articles borrow the parent's; people are described only by their public work (Akul, 2026-12-24)
- **Answer key (recorded):** in linking, the item with the exact name counts as correct when it
  has an English Wikipedia article; different things stay wrong. Measured only on a new held-out
  set written after this decision (held-out 5).
- **Thin article, parent too:** if the item's article gives under 1,500 characters of usable
  passages, passages from its parent's article (Wikidata P279, then P31) fill the rest of the
  budget, and every element cites the article it came from. Broad classes ("activity", "video
  game", "television series", "human"...) are never used. Spike over all 384 seeds: 1 thin
  seed (Model building). Its parent is "scientific modeling", a weak match. The live lean
  pass still gave 4 kit-building elements. Left for Akul in the review page.
- **People and groups (fandom of their work):** code, not the model, decides what is read. An
  item that is a human or a musical group gets only work sections: career, albums, tours, and
  year-titled career chapters ("2014-2018: 1989 and Reputation"). It never gets the lead, a
  personal section, or a heading that mentions marriage or children. Any paragraph that
  mentions personal life (marriage, relationships, family, birth, death, health, legal,
  religion, politics, wealth) is dropped before the model sees it. Any element that still
  mentions it is dropped. Each element's description is the verified quote from the source,
  not the model's words. The spike found a model-written description that was a claim about
  the person ("released music to connect with her teenage experiences"). No other article is
  mixed into a person's schema. 11 seeds are people or groups. Live check (local model): Taylor
  Swift, Beyoncé, Agatha Christie, no personal fact in any element. Red-team test:
  `test_D_069_red_team_a_singer_is_described_only_by_her_work`.
- The rules apply to every pass (lean, full, deeper nodes). Schemas cached before the rules were
  built are rebuilt when they are thin or about a person; the rest are kept.
- **Rejected:** a prompt instruction alone ("don't mention personal life"; nothing enforces
  it); dropping people as hobbies (Akul allowed them); hand-picked parents per seed (384 seeds,
  1 thin); also reading the parent for full articles (dilutes sources).

## D-070 Token checks allow 30 s of clock skew (2026-12-24)
- Python tests failed about 2 runs in 16 with every request a 401 right after a token was
  issued (a different test each time; order is fixed, so timing). PyJWT refuses a token whose
  `iat` is later than now, and WSL2 can step the clock back when it resyncs. `verify_token` now
  passes `leeway=30` s (PyJWT's documented remedy). A token issued over a minute ahead is still
  refused (test). Afterwards: 8 of 8 full runs passed. That supports, but doesn't prove, the
  cause; if it comes back, log the 401 detail first.
- **Rejected:** dropping the `iat` requirement; retrying in tests (hides a real bug).

## D-071 Linking measured on held-out 5: 0.958 (FR-INT-1) (2026-12-24)
- Held-out 5 (24 cases, 2 per category, one nonsense) was written after Akul's answer-key
  decision, frozen and committed (0fdc110), then run once with the local model.
- **Result:** top-1 **0.958** (23/24), target 0.85; median 10.3 s, p95 14.2 s. The exact-name
  rule accepted no case (strict score the same). Miss: "percy jackson books" -> The Lightning
  Thief (the first book) instead of the series; the series was not among the candidates.
  Report: evals/reports/m2-linking-heldout5.json.
- **Caveat:** held-outs 1-4 scored 0.667-0.79 with the same code. This set has more
  distinctive names and fewer narrow-vs-broad phrasings. FR-INT-1 passes on the agreed
  procedure, but the spread says one set is not proof. The usability test and real learner
  text will show more; held-out 5 is now spent.

## D-072 The web profile runs on /v1/me/hobbies (FR-PROF, FR-INT-5, FR-HOB-4) (2026-12-24)
- **Choice:** the localStorage mock is gone. `useProfile` keeps its shape and is backed by the
  API: add (POST, with the chip's QID), remove (DELETE, with the purge choice), reorder and
  versus rounds (POST pairwise; the server refits the weights), go deeper (PATCH with the
  child node). A change shows at once; a refused one is undone, and the server's reason is
  shown (cap, rate limit). Statuses follow `hobby_status` events, refetching the list. While
  a hobby is resolving and the stream is down, the list is polled every 5 s.
- `UserHobby` gained optional `category`, `labels` (L1..L3), `qid` and `description`. The
  server reads them from the shared node cache. The L0 node id is fixed per category, so a
  hobby still resolving has its category too.
- "Favourite part" chips are the hobby's real L2 children (`/v1/hobbies/{node}/children`).
  The made-up parts are gone; until the graph has children, no chips are shown.
- **One stream per tab:** the session stream is now one shared EventSource, used by compile
  progress and hobby statuses. Each hook subscribes; it closes when the last one leaves.
- **e2e stays hermetic:** the compile worker now replays the profiler's Wikidata/Wikipedia
  calls from `evals/cassettes/e2e/http-profiler.json`, its own file, so two workers never
  write one cassette. Recorded once on a fresh stack (empty cache, like CI), with the local
  model, in `auto` mode (existing recordings kept, misses recorded).
- **Rejected:** keeping the mock beside the API (two sources of truth); polling only (the
  stream already carries `hobby_status`); a second EventSource for hobbies (two connections
  per tab); recording e2e on the pre-warmed m2 database (CI's empty cache would miss).

## D-073 Pre-warm paces its Wikimedia calls (2026-12-24)
- Pre-warm after D-069 got HTTP 429 from Wikidata: first on the all-claims lookup (fixed:
  `wbgetclaims` for P31/P279 only), then on every endpoint, once the client had made hours of
  calls. A retry after Retry-After was not enough. Now there is a 1 s pause after each seed
  that called Wikimedia, and 60 s after a 429. A schema built under the D-069 rules skips the
  lookup ("kept"); an older valid one is "checked". Runs were stopped instead of retried
  while rate-limited. The seeds that failed keep their older schemas (new ones resolve on
  pick), and tonight's cron retries them.
- **Rejected:** more retries in a tight loop (impolite, and it deepens the limit); parallel
  requests.

## D-074 The full schema pass fits the local context (FR-INT-3) (2026-12-24)
- **Found while recording e2e:** every background full pass failed live ("no valid reply").
  With 9,000 characters of passages, the prompt left 320 of the 4,096 context tokens for the
  reply, so the JSON for 8-14 elements was cut off. Hobbies kept their lean schemas (Ready),
  so nothing visible broke, but no full schema was ever stored.
- **Choice:** the full pass reads 5,000 characters and asks for 1,536 tokens. A test checks that
  both passes (lean and full) fit the default context with their whole reply. Live check
  (badminton): 14 cited elements in 128 s.
- **Rejected:** a bigger `num_ctx` (memory and CPU time on every local call; NFR latency is
  measured CPU-only); dropping the full pass (FR-INT-3 asks for it).
- e2e: the recorded full passes no longer match the new prompt. Their misses are logged in
  the background job; Ready statuses and the e2e checks don't depend on them. Re-recorded on a
  clean stack (13:00-13:18 UTC): 34 jobs done, 3 full passes timed out (two jobs share the CPU
  model; a full pass alone takes ~2 min). The clean replay passes (14/14); those 3 are the
  only misses. Open: the local timeout for full passes, or one local job at a time for them.

## D-075 Linking is measured pooled across all held-out sets (Akul, 2026-12-24)
- **Akul's rule:** don't pick the set that passes. The FR-INT-1 target (0.85) counts only on
  the pooled top-1 over every held-out set, with the current linker, reported with a 95%
  interval and per set. The pool is frozen (`evals/golden/linking_pool.sha256`, checked by a
  test). A set is never replaced or dropped; a new set is only added. If the pooled result is
  under 0.85, FR-INT-1 stays an open M2 item and the linker is fixed, not the test.
- **This supersedes D-071's pass.** Held-out 5's 0.958 is one set and does not count alone.
- **Pool:** held-out 1-5, 120 cases, all scored again now with the current code and the
  exact-name answer key (D-069, decided before this scoring). Caveat: sets 1-4 were seen
  while the linker was built (D-054..D-057), so the pool is somewhat optimistic about them.
  The reports say so.
- Command: `uv run python -m evals.linking --pooled --out evals/reports/m2-linking-pooled.json`
  (local model, about 25 min, a progress line every 10 cases).

## D-076 The full schema pass may run longer locally (FR-INT-3) (2026-12-24)
- 3 of the e2e recording's full passes timed out at 180 s. A full pass takes ~130 s alone on
  the CPU model, longer beside a compile or embeddings. `Router.structured` takes an optional
  `local_timeout_s`; the full pass (background work) asks for 420 s. Every other call keeps
  180 s. Time queued for the local slot still doesn't count (D-031).
- **Rejected:** a higher global timeout (would slow the learning loop's fallback); a smaller
  full pass (D-074 already sized it to fit the context).
- **Result (13:21-13:44 UTC, local model, current code):** pooled top-1 **0.858** (103/120),
  95% CI **0.785-0.910**; strict answer key 0.808 (the exact-name rule accepted 6). Per set:
  1: 0.958 (23/24), 2: 0.917, 3: 0.833, 4: 0.667 (16/24, CI 0.467-0.82), 5: 0.917. Two
  misses are Wikimedia "search too busy" errors, counted as misses (D-056).
- **Reading:** the point estimate clears 0.85, but not with confidence. The interval reaches
  0.785, and sets 1-4 were seen while the linker was built. Counted as met under Akul's rule,
  with a standing watch: each new held-out set is added to the pool, and if the pooled number
  falls under 0.85, FR-INT-1 reopens. 17 misses: 8 retrieval (plural/synonym/part-of: "half
  marathons", "lino printing", "electronics kits", "whales"), 7 picks with the answer in the
  candidates ("drumming" -> drum, "wild swimming" -> swimming, "rock collecting" -> fossil
  collecting), 2 errors. Next linker work, if pursued: retrieval for plurals and synonyms.
  Report: evals/reports/m2-linking-pooled.json.

## D-077 A thin seed's parent stays in its domain (Akul, 2026-12-24)
- Akul: Model building -> "scientific modeling" is a wrong parent, not a weak one. Fixed with a
  curated parent (`sources.PARENT_OVERRIDE`: model building -> scale model, Q6498959) and a
  general check: a parent whose Wikidata description is scholarly ("scientific", "academic",
  "branch of science", "theory", ...) is never mixed into a seed whose own description is
  not (`sources.same_domain`); the thin article then stands alone. Logged as
  `profiler.parent_other_domain`.
- **Rejected:** a list of banned parent items (doesn't generalise); class checks on P31/P279
  (scientific modeling's classes are "representation", "modeling and simulation": nothing
  marks it scholarly but its description).

## D-078 Seed list approved (Akul's review, 2026-12-24)
- Dropped as near-synonyms: Amateur astronomy, Ornithology, Grilling, Ceramic art,
  Meteorology, Paleontology, Bread, Microcontroller; also Comics artist, Black hole.
  Replaced: Personal computer -> Homebuilt computer ("PC building"), Motorcycle ->
  Motorcycling, YouTube -> Vlog ("Video creation (vlogging)"). Kept Ancient Egypt and Rome.
- Refills to keep 30+ per category (all 31-32 now): Citizen science, Nature photography,
  Foraging, Herpetology (science), Charcuterie (food), Weaving (art).
- Rule: no near-synonyms on one card; a distinct sub-hobby may sit beside its parent
  (`independent` pairs: Bouldering, Sourdough, Mountain biking, Watercolour, Marathon, Drone
  racing). Drone is shown as "Drone flying"; Model building as "Scale modelling".
- `approved_display`: names Akul approved word for word, which need not be the item's own
  names (D-064 still holds for `display`); checked as plain text, at most 60 characters.
  People are named by their work: "Taylor Swift's music", "Christopher Nolan films",
  "Agatha Christie novels", ...
- Titles: Overwatch -> "Overwatch (2023 video game)" (the plain title is now the franchise;
  "Overwatch (video game)" redirects to a disambiguation). Vinland Saga (manga) and Pokémon
  (Q864, the franchise, in both Anime and Games) were already right.
- New seeds are pre-warmed by the nightly job. The seed list is approved.

## D-079 Linker: names first, then the model; transient errors retried (Akul, 2026-12-24)
- Akul: the 0.858 pool counts on paper; fix the three miss types in the linker, not the tests.
- **Search:** a direct Wikipedia title lookup, with redirects, over the text, its core name
  (D-056) and the singular of each (a light lemma), one request; English Wikidata aliases are
  fetched with the labels. Generic suffixes gained kits, episodes, seasons.
- **Ranking:** a candidate whose title, redirect, label or alias is one of those forms "names
  the hobby": it comes first and is marked for the model (`hobby_link` v3: prefer it when it
  fits the category, pass it over only when its description shows something else).
- **Rejected:** taking a direct title hit as the answer without the model. Spike on the pool's
  rows: 10 fixes, 10 breaks (mostly "List of ..." pages and tools such as Potter's wheel).
  A separate reranking model: not needed unless the dev run shows ranking misses remain.
- **Transient errors:** `wikipedia.get(attempts=)`; linking asks for 4 attempts, backing off
  2, 4, 8 s (or Retry-After, if longer) after busy errors, 429 and any 5xx. The learning loop
  keeps 2 attempts, now also for 500/502/504. The evals still count a final failure as a miss.
- Spike guard: the eval test caught a held-out phrase I had put in the v3 prompt as an
  example; replaced with generic wording before any run.

## D-080 Held-out 6: a fresh, frozen set in the pool (2026-12-24)
- 63 cases (5 per category, 3 nonsense), written after the D-079 code and before any linker
  output on it. No phrase and no answer item repeats any earlier set (27 drafts were replaced
  for that). Answer key: Wikipedia titles chosen by judgment, resolved to items (redirects
  followed, disambiguations refused). Frozen by hash in `linking_pool.sha256`, which only
  grows.
- Goal (Akul): pooled >= 0.85 AND set 6's 95% lower bound >= 0.80 (about 55/63 or better).
- **First scoring (14:12-14:50 UTC, D-079 linker, local model):** pooled 1-6 **0.885**
  (162/183), 95% CI **0.831-0.924** (strict 0.847): the pooled target is met with confidence.
  Set 6, unseen, scored once: **0.889 (56/63), CI 0.788-0.945**: lower bound under 0.80, so
  Akul's goal is NOT met yet. Per set: 0.833 / 0.958 / 0.833 / 0.875 / 0.917 / 0.889.
  Dev (golden) 0.881 -> 0.933. Report: evals/reports/m2-linking-pooled-v2.json.
- Misses: 6 "none" picks with the answer in the candidates (4 are authors or artists:
  v3's "a person who plays" line pushed the model off people, a regression from the earlier
  run); a "List of" page; leading verbs ("learning japanese") blocking search; part-of picks
  (pottery wheel -> potter's wheel). From here set 6 counts as seen (D-081).

## D-081 Linker: authors and artists kept, verbs dropped, lists out; held-out 7 (2026-12-24)
- From set 6's first scoring: `hobby_link` v4 replaces v3's "a person who plays" (it made the
  model refuse authors and artists: Beethoven, Agatha Christie, Terry Pratchett, Neil
  Gaiman) with "an author, artist, composer or director, or their books, music or films:
  the person is the hobby" (D-069: their public work). A leading verb or article
  ("learning", "playing", "the", ...) is dropped as another name form and searched too;
  items labelled "list of", "outline of", ... are never candidates.
- **Set 6 is now seen**: these changes were made after reading its misses. It stays in the
  pool, frozen; its first score (0.889, CI 0.788-0.945) is the unseen number on record.
- **Held-out 7** (63 cases, same rules as D-080, no phrase or answer item from any earlier
  set; 10 drafts replaced) was written and frozen before any run of the D-081 linker. It is
  the new unseen check: goal pooled >= 0.85 and set 7's 95% lower bound >= 0.80.
- **Rejected:** scoring set 6 again as if unseen; replacing set 6.
- **Result (15:12-15:55 UTC, D-081 linker, local model, run once):** pooled 1-7 **0.931**
  (229/246), 95% CI **0.892-0.956**, strict 0.907; no Wikimedia errors (retries held).
  **Held-out 7 (unseen): 0.937 (59/63), CI 0.848-0.975.** Akul's goal (pooled >= 0.85 and an
  unseen set's lower bound >= 0.80) is met. Per set: 0.917 / 0.958 / 0.833 / 0.917 / 0.917 /
  0.968 (6, seen) / 0.937. Dev 0.950. Set 7 misses: fallout games -> Fallout (the first game,
  not the franchise), jane austen novels -> none (an author still refused once), hiking the
  appalachian trail -> hiking, building websites -> website. Report:
  evals/reports/m2-linking-pooled-v3.json.

## D-082 Second-reader verdicts on the linking key (Akul, 2026-12-24)
- Akul checked 20 random pooled cases: 18 agree. Verdicts live in
  `evals/golden/linking_adjudications.json`; the frozen set files are never edited (their
  hashes still match). The eval applies them: an accepted item counts as right (strict too),
  a rejected item never counts, even as the frozen key or by the exact-name rule.
  - held4-16 "indoor climbing": the key (climbing, Q22857) is wrong, too broad. Accepted:
    climbing wall (Q1427951), indoor climbing (Q995878). Rejected: Q22857.
  - held-01 "the witcher" (Games card): the key's item (Q11835640) is wrong as described
    (novels). Accepted: The Witcher video game series (Q18935909). Open question for Akul:
    Q11835640's English Wikipedia article is the franchise page ("The Witcher, fantasy
    franchise"), which Akul's "or franchise" would allow. Until he confirms, it stays
    unaccepted.
  - held2-17 "pencil drawing": both drawing (Q93184) and pencil drawing (Q6791777).
- **Effect on the score** (`--rejudge`, the same runs, no re-scoring): pooled top-1 unchanged
  in all three runs (0.858, 0.885, 0.931): the linker had already picked the indoor item,
  the game series and the exact pencil-drawing item, counted right only by the exact-name
  rule. Strict rises: 0.808 -> 0.825, 0.847 -> 0.863, 0.907 -> 0.919.
  Report: evals/reports/m2-linking-pooled-v3-adjudicated.json.
- "The picked category should inform linking": it does already. The category word is added
  to the Wikipedia search and passed to the model, and in the latest run "the witcher" from
  Games linked to the video game series.
- **Resolved (Akul, 2026-12-24):** the frozen "the witcher" item (Q11835640) is accepted for
  the Games card: its English Wikipedia article is the franchise page, which covers the
  games. Both it and the video game series count. Scores: unchanged (`--rejudge` of the
  latest run: 0.931, strict 0.919).

## D-083 A quote is evidence when verbatim in its passage, or nearly so (2026-12-24)
- 10 seeds were thin (1-2 cited elements; Ready-on-pick still 97.4%). Spike on three (Rock
  climbing, Breaking Bad, Beekeeping): every drop was "quote not in passage". Of those: the
  quote verbatim in a different passage than the model named ("producing methamphetamine":
  P5 named, in P1); near-verbatim slips at a quote's edge (87-98% of the quote as one
  verbatim run); and true inventions (a quote found nowhere), which must stay dropped.
- Rule (`extraction.evidence`): keep an element when its passage holds the quote verbatim;
  else when exactly one other passage holds it verbatim (cited there); else when the named
  passage holds a verbatim run of at least 6 words and 75% of the quote. A paraphrase, a short
  run or a quote found in two passages is dropped. Every kept element still has verbatim
  evidence in the passage it cites (FR-INT-3, 100% citations).
- `RULES_SINCE` moves to 18:00 UTC (a past time: a future one makes fresh schemas look
  outdated, the same slip as D-069 once): the next pre-warm rebuilds cached thin and people schemas.
- **Rejected:** fuzzy similarity over the whole quote (would accept paraphrases); asking the
  model to repair quotes (a second call per element, and still unverified).
- **Result:** pre-warm 18:07-18:36 UTC rebuilt 21 schemas (0 failures). Ready-on-pick 97.4% ->
  **99.2%** (376/379); still thin: Bluey, Athletics, Street food.

## D-084 Citations store the exact source text; risky near-matches are rejected (Akul, 2026-12-24)
- Akul: the D-083 near-match rule is fine for matching, but what is stored and shown is always
  the EXACT source text from the passage, never the model's version of the quote. A near-match
  is rejected when the differing words include a negation or a number.
- `Citation.quote` (HobbySchema, optional so older cached schemas stay valid): the passage's
  own text, cut at the matched words (offsets of the same words the matcher compares); for a
  near-match, only the verified run. At most 400 characters, no links. For a person or group
  the description is this exact text too (D-069 used the model's quote).
- Rejection: on the near-match path, any differing word (quote words outside the run, and the
  passage words beside it) that is not/no/never/nor/none/nothing/neither/cannot, a "n't"
  ("t"), or contains a digit drops the element. Logged as `profiler.quote_rejected`.
- Older schemas: people's (and thin ones) rebuild via `RULES_SINCE` (18:40 UTC, a past time);
  others lack the quote field but show nothing wrong. The pre-warm rebuilds them within its
  budget; a learner's pick never triggers that rebuild (it would make seed picks slow). No
  screen shows citation quotes yet; M3/M4 must show `quote`, never a model string.
- Tests: exact text with the source's case and punctuation; negation, "n't", "never" and a
  changed year rejected; the same slip without them accepted (run only); extract stores the
  source text; pre-warm rebuilds an unquoted schema.

## D-085 Hobby choice mode: best fit by default, favourites first as a setting (Akul, 2026-12-24)
- Akul: new requirement for the M6 selector. Setting "How we pick your hobby": "Best fit for
  each topic" (default) or "My favourites first" (the current formula). Best fit ranks only
  the learner's own eligible hobbies with P's weight 0 and the others renormalised;
  preference only breaks ties within 0.03. "Try another hobby" in both modes, overrides still
  weight 0.5. A reason label on the lesson. Stored per user; guests default to best fit.
  Documented now (SRS 4.4.3, FR-SEL-12 to 14, change log; PROMPT 5.11 and M6;
  docs/plans/M6.md), built in M6.
- Decisions I made, with the rejected options:
  1. Tie-break order in best fit: keep the existing variety rule, then P. Rejected: P first
     (preference would decide most near-ties, against "only as a tie-breaker"); dropping the
     variety rule (an approved M3 behaviour).
  2. The chip's action is renamed "Change" -> "Try another hobby" (Akul's wording), in both
     modes. Rejected: keeping "Change" next to a second "Try another hobby" button (two
     controls for one action).
  3. Reason labels: "Picked: best fit for this topic", "Picked: one of your favourites that
     fits", "Picked by you" (after an override). Rejected: showing the fit score (numbers
     invite gaming and mean little to a learner).
  4. Storage: a `users.hobby_choice_mode` column (best_fit | favourites, default best_fit),
     served by `GET/PATCH /v1/me/settings`. Rejected: a generic key-value settings table
     (no schema check, harder per-mode metrics).
  5. The mode joins the selection cache key and the logs (mode, weights), so a change never
     serves a stale pick and replay can compare modes. The concept in progress keeps its
     hobby.
  6. Fit bands in the switcher use the active mode's Fit (order and bands agree). Rejected:
     preference-free bands in favourites mode (a "Stretch" hobby could rank above a "Great").
  7. M3 ships the current formula (= favourites mode) without the setting; M6 adds the
     setting and makes best fit the default. Rejected: pulling it into M3 (Akul: build in M6).
- Risk row "selector picks a hobby the learner barely knows" updated: preference no longer
  guards it by default, so the mitigations are own-hobbies only, the reason label, one-click
  "Try another hobby", favourites mode, and override rate per mode.
