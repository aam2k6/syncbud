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
- **Decision:** the pair is labelled `same: true`. **Confirmed by Akul (2026-12-23):** "Correlation
  and Slope" covers "slope", the same rule as "Prior, Likelihood, and Posterior".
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
- **Changed at the M1.5 merge:** the allowance is now 60 s, M1.5's value (D-102).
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

## D-034 M1.5 held-out aims
- **Decision:** `evals/golden/heldout_aims.jsonl`, 10 DRAFT aims on subjects outside the 15
  tuning aims (variance, moles, DNA replication, conservation of energy, sorting, opportunity
  cost, area of a circle, budgeting, musical intervals, the water cycle), in the same format.
  The harness reads it with `--aims-file`; a test keeps it separate from the tuning set.
  Scored only at M1.5 checkpoints, never in spikes.
- **Why:** the plan's candidates "inflation" and "plate tectonics" were used for the ADR-007
  timing runs; their compiled maps sit in the dev database, so I replaced them with
  opportunity cost and the water cycle.
- **Rejected:** keeping them (already seen in this milestone's work); drawing held-out aims
  from the seed list (seeds are cached by design).

## D-035 Leakage guard: golden references are never compile sources
- **Decision:** three checks. (1) `test_D_035_runtime_code_never_reads_golden_references`: no
  file under services, packages, apps/web/src or data mentions the golden paths or their
  fields. (2) The harness (`leakage_problems`) marks an eval compile as an error if any source
  is not a public `https://` Wikipedia page or names the repo or a golden file; eval compiles
  get no uploads. (3) No golden aim's text names all its own reference concepts. Any new
  source kind (M1.5 idea 3: Simple English Wikipedia; OpenStax ruled out by D-099) must be added to
  `EVAL_SOURCE_KINDS` explicitly, with its own check that it is a public page.
- **Why:** M1.5 tunes for recall against the golden references; if they reached the compiler
  (as a source, a seed or a prompt example), recall would rise without the product improving.
  Akul asked for the guard to be in the plan, with a check.
- **Rejected:** a review-only rule (no check); scanning every prompt for the reference list
  (concept names appear in Wikipedia text by nature, so it would flag honest compiles).

## D-036 Concepts left "preparing" are filled in the background
- **Decision:** a compile that ends with missing details saves the map as `partial` and marks
  those concepts `preparing` (column `concepts.preparing`, migration 0006). The compile worker
  then queues `fill_aim_job`, which re-runs only the per-concept stages (details, kernel task,
  check questions) for those concepts, starting with calls of 2 concepts and retrying 1 at a
  time. It saves them, patches the stored graph, and sets the aim to `ready` when none are
  left. Attempts: 3, at 0 s, +2 min and +10 min; after the third, `compile.fill_gave_up` is
  logged as an error and the aim message says "N of M concepts could not be prepared yet."
  (rule 6: never retry forever). The map shows these concepts as "Being prepared" (API state
  `preparing`, A2UI `pending`); opening one returns 409 and the web shows a notice; the start
  concept skips them; a partial map page refreshes every 15 s and on the live event.
- **Why:** ADR-007 condition (Akul): no concept may silently end without questions; mark it
  "preparing" and fill it in the background. The per-concept stages reuse the compile code
  (`build(deps, fill=True)`), so a filled concept is built exactly like a compiled one.
- **Tests:** core (fill only the given concepts, small calls first, still-failing concepts
  reported), worker (partial -> fill -> ready with one event; retries then a loud give-up;
  duplicate jobs are no-ops), API (map states, 409, start skips), Postgres integration (fill,
  graph patch, status), web unit tests, and an e2e test that marks a compiled concept with a
  test-only route (registered only with the e2e answer-key flag, D-018).
- **Rejected:** recompiling the whole aim (minutes of CPU and new drafts for 1-2 concepts);
  keeping the placeholder details as a usable lesson (the D-032 problem); filling inside the
  compile job before saving (the learner would wait for the slowest concept); retrying until
  it works (rule 6); making a filled map cacheable again (its graph was assembled before the
  fill and the cache key was skipped; a later compile of the same aim caches normally); an e2e
  test of the real fill (the replay cassette has no recording for the small fill calls, so it
  would test cassette misses rather than the feature).

## D-037 Cached aims open with no model call (ADR-007 condition b)
- **Decision:** the compile looks up the shared cache first (embedding of the canonical key).
  If the best row's own key equals this aim's canonical key, the map is served with no model
  call. If it matches only by similarity (>= 0.92), the safety gate runs (output budget 384
  tokens, leaving room for gpt-oss's low-effort reasoning) and the cached map, with its stored
  aim type, is served. On a miss the order is safety, aim type, grounding as before. If the
  embedder is down, the cache step is skipped and safety still runs. Production keeps the local
  model loaded (`OLLAMA_KEEP_ALIVE=-1`; dev stays 10m). A `compile.cache_hit` log line records
  exact or near.
- **Why:** p95 <= 5 s for cached aims (Akul's ADR-007 condition b). Measured CPU-only: exact
  0.5-2.6 s (n=13), near 2.6 s warm, 19.2 s on a cold model load (n=3).
- **Safety argument for skipping the gate on exact keys:** a cacheable row is written only by
  a compile that passed the safety gate for that canonical key, or by a seed phrasing from the
  reviewed seed list (ADR-009). The same normalised text gets the same verdict.
- **Rejected:** storing verdicts per seed phrasing (way 2 in ADR-007; not needed, see above);
  serving near matches without a safety check (a different text needs its own verdict);
  skipping the cache when the aim type is vague (a near match to a compiled aim is specific
  enough); a 64-token safety budget (gpt-oss counts reasoning tokens in the budget).

## D-035 fix (Akul, 2026-12-23): the guard blocks an aim's own references, not new sources
- **Decision:** each golden aim (15 tuning, 10 held-out) records `reference_sources`: the
  syllabus, standard or course outline its essential concepts are checked against (title, URL,
  section, coverage `concepts` | `course` | `partial`, and what was checked when), plus
  `reference_gaps` for concepts that reference does not clearly cover. An eval compile is an
  error only if one of its sources matches that aim's reference (normalised URL prefix, or
  the same title). The allowed compile sources (English Wikipedia, Simple English Wikipedia,
  and until D-099 OpenStax) are listed by host in `data/config/compile_sources.yaml`; a source outside it is
  reported per case (`unlisted_sources`), never an error. The other two checks stay (runtime
  code never reads golden files; no aim names all its own references). A test also keeps
  every reference off the allowed hosts, so a reference never blocks an allowed source.
- **References chosen:** College Board AP Course and Exam Descriptions (Statistics,
  Microeconomics, Biology, Chemistry, Physics 1, Computer Science A, Music Theory), Common
  Core (HSA-REI.B.4, 8.G.B, 7.G.B.4), NGSS MS-ESS2-4, the 2021 National Standards for Personal
  Financial Education, MIT OCW (18.05, 6.006, 6.042J) and NCERT Class XII Biology ch. 7. Each
  was fetched; PDFs were text-searched for every concept.
- **Flagged (no aim is unsourced, but these references are partial or course-level):**
  vaccines (NCERT 7.2 read only in part; herd immunity not seen), recursion (AP CSA is Java;
  call stack and stack overflow not found), sorting (stability and n log n wording not in AP
  CSA), binary search (logarithmic time not in AP CSA), compound interest (exponential growth
  not named), quadratics (discriminant only implied), water cycle (infiltration not named),
  circle area (the slices argument not named); bayes, big-o, hash tables, modular arithmetic
  were checked at course-description level only.
- **Backfilled:** the concept lists were written before any reference was recorded; the
  references are the documents that best cover them, not their origin.
- **Rejected:** keeping "non-Wikipedia is an error" (blocks OpenStax and Simple Wikipedia);
  erroring on sources outside the config (would block new sources, which Akul ruled out);
  OpenStax or Wikipedia as references (they are allowed compile sources); NCERT for every aim
  (ncert.nic.in did not answer direct requests; only one chapter was reachable).

## D-034 update: held-out set approved and frozen (Akul, 2026-12-23)
- Akul's review applied (moles + "the mole as a counting unit", energy-conservation + "law of
  conservation of energy", comparative advantage optional, budgeting methods optional with the
  50/30/20 alias moved there, renames for sorting and intervals, new aliases). Review fields
  removed. `test_D_034_heldout_set_is_frozen` pins the file's SHA-256; changing it needs Akul.
- Aliases may now name optional concepts too (the matcher already used them).

## D-038 Cloudflare Workers AI is the second gpt-oss-120b provider
- **Decision:** the hosted chain is Groq gpt-oss-120b, then Cloudflare gpt-oss-120b, then the
  weaker Groq models, then local. `CLOUDFLARE_API_TOKEN` (Cloudflare's own name) is accepted
  as an alias of `CLOUDFLARE_API_KEY` (LiteLLM's), in `from_env` and in docker-compose.
- **Checked:** one small request through the router's LiteLLM path (safety gate, "Learn how
  fractions work"): `allow`, 7.9 s, provider `cf-oss120`. The key was never printed.
- **Why:** the plan keeps quality steps on the strongest model; a weaker fallback ahead of the
  same model on another provider contradicts it.
- **Rejected:** editing Akul's .env to rename the variable; Cloudflare last (old order).
- **Watch:** 7.9 s is close to the 8 s learner-facing hosted budget; compile calls use the
  longer background budget. The daily neuron cost per call is still to be measured (plan 1).

## D-039 Hosted budget for M1.5 runs
- **Limits (official pages, 2026-12-23):** Groq gpt-oss-120b free: 10 RPM, 100 RPD, 8K TPM,
  200K TPD. Cloudflare Workers AI free: 10,000 neurons/day; gpt-oss-120b costs 31,818 neurons
  per M input and 68,182 per M output tokens.
- **Per call:** recorded gpt-oss-120b calls average 777 input + 651 output tokens, so about 70
  neurons on Cloudflare. Cloudflare's daily cap is set to 120 calls (the router stops at 80%,
  96 calls, about 6.7K neurons), up from a guessed 40. Groq stays at 100 (stops at 80).
- **Per day:** about 176 gpt-oss-120b calls. A hosted compile makes about 17-25 calls before
  the step 2 cuts, plus judge calls on new matches, so about 6-8 aims a day: the 15 tuning
  aims take two days; held-out runs only at checkpoints.
- **Run rules:** `--hosted strong` uses only gpt-oss-120b (Groq, then Cloudflare) with the
  local model unreachable, so a hosted recall number never mixes in the 4B model. The
  compile router and the judge share one usage counter. Before each aim the harness checks
  the calls left today; below 25 it stops and marks the rest `not_run` (recall is averaged
  over the aims that ran). Each case records `calls_by_model`. A progress line with an ETA
  every minute; an aim with no result in 30 minutes fails (rule 6). Recorded calls replay
  from the hosted cassette on later days, so a run resumes where it stopped.
- **Rejected:** the default chain (gpt-oss-20b and qwen fallbacks would blur what the number
  measures); spending quota on probes; running held-out aims during tuning (D-034).
- **Persisted counts (Akul, 2026-12-23):** daily counts per provider live in one JSON file
  per UTC date (`~/.cache/syncbud/llm-usage/YYYY-MM-DD.json`, file-locked;
  `SYNCBUD_LLM_USAGE_DIR` overrides), shared by every run and kept across restarts. Minute
  counts stay in memory (they only pace one run). Cassette replays no longer count: replies
  carry `replayed`, and the router counts only calls that reached a provider. Redis was
  rejected for evals: the eval setup runs without it (only the kernels container).
- **Measured on 2026-12-23 (first run):** 7 aims compiled before the stop, 13-27 calls an aim
  (about 20). Cloudflare billed tokens for 67 compile calls: 27,414 in + 76,724 out (gpt-oss
  reasoning counts as output), about 6,100 neurons, so about 91 neurons a call, not the 70
  estimated. Cloudflare's daily cap is now 100 calls (stops at 80, about 7,300 neurons, room
  for the estimate's error and the late-reset report in cloudflare-docs issue #34137). The
  dashboard figure is still to come: the API token cannot read account analytics (Akul).
  Daily budget: about 160 gpt-oss-120b calls, about 7 aims a day.
- **Replays:** a replay run uses an in-memory counter and a cassette miss is never counted;
  before this fix, a replay near the cap counted its misses, cut both providers off and
  failed 5 of 7 aims.
- **Reporting (Akul):** a run that stops on quota is reported as "partial (N/15 aims)", never
  as the hosted recall. The official hosted recall needs all 15 tuning aims compiled under
  the same code; the same rule applies to the 10 held-out aims.

## D-041 Hosted gpt-oss fixes, in Akul's order (2026-12-23)
Source: docs/analysis/hosted-vs-local-2026-12-23.md (truncated Cloudflare replies, coarse
gpt-oss drafts). Akul approved fixes 1-5 in this order, with a guard on fix 4.
- **1. Reasoning allowance:** hosted gpt-oss calls get `max_tokens` + 2,048
  (`REASONING_ALLOWANCE` in the router): gpt-oss counts reasoning as output, and Cloudflare
  replies stopped at exactly the 2,048 cap. Only gpt-oss on hosted providers; local budgets
  are unchanged (they fit `num_ctx`). Groq's 8K TPM still holds: the largest prompt is about
  2.5K tokens, so one call stays under 7K. Rejected: raising every schema's budget (the local
  model would run out of context).
- **2. Cloudflare through its OpenAI-compatible endpoint** (`/ai/v1/chat/completions`, LiteLLM
  `openai/` provider, `reasoning_effort=low`), so both providers run gpt-oss at the same
  effort. The provider spec names its key and account variables; the transport reads them at
  call time, so neither the request nor a cassette holds them. Verified with 3 requests
  (counted in the daily file): low effort accepted, JSON mode works. Rejected: staying on the
  native API (LiteLLM rejects `reasoning_effort` there, so it ran at medium); a raw `httpx`
  client (a second code path for one provider).
- **3. A lost draft is retried once** with a new seed before consensus (seeds 4, 5): with 2
  drafts, 2-of-3 consensus becomes "both agree", a stricter rule than intended. One retry
  only; if it fails too, consensus runs on what there is, as before. Rejected: drafting 4 up
  front (a quarter more calls on every aim).
- **Effect on the hosted baseline:** the requests change (model id, max_tokens), so run 1's
  cassette no longer replays; run 1 stays the "before" number (partial 7/15, 0.644) and the
  hosted recall is measured afresh on all 15 tuning aims with fixes 1-3 (about two days of
  quota, D-039 rules unchanged).

## D-042 Fix 4 with Akul's guard: precision, map size and a concept cap (2026-12-23)
Akul: "recall must not rise just by listing more concepts. Track map size and precision (share
of map concepts the judge rates relevant and intro-level) alongside recall, report both, and
set a sensible concept cap. Keep examples out of golden and held-out aims."
- **Precision:** the judge model (gpt-oss-120b, as for recall) rates each map label against
  the aim: `relevant` (needed for the aim or a direct part of it) and `intro` (belongs in a
  first course on it). Precision = share rated both. One request per map (up to 20 labels),
  cached per (version, aim, label), so rescoring is free and a label shared by two maps is
  rated once. A label the judge skips counts as not relevant. Reports carry `precision`,
  `map_size` and `off_aim` (the labels rated down, with reasons) per aim, and
  `mean_precision`, `mean_map_size`, `max_map_size` beside `mean_recall`. Rejected: rating the
  whole map at once (scores not reusable across maps); embedding similarity to the aim (it
  cannot tell an extension from a basic); counting golden-matched labels only (it would punish
  correct concepts the golden list does not name). Known bias: on hosted runs the judge is the
  model that drew the map; the comparisons that matter (v1 vs v2, same compile model) share it.
- **Cap: 15 concepts** from the model (consensus plus coverage additions; consensus keeps the
  best-supported clusters, foundations first on ties; a fallback draft is cut to its first
  15). Headings of the learner's uploads are exempt (FR-AIM-3, Must). 15 is about twice the
  largest golden essentials list (7, range 4-7 across tuning and held-out), above every v1
  map so far (local max 14 in eval-smoke, hosted at most 13), so it does not change the
  baseline; the v2 prompt asks for 5 to 12. Rejected: 10 (would cut v1 maps and move the
  baseline under the change being measured); 20 (no constraint); a cap on the prompt only
  (the model does not have to obey it).
- **Acceptance of skeleton.v2** (on the 15 tuning aims, local first, then hosted): mean recall
  rises; mean precision does not fall by more than 0.02 from v1 under the same judge; the
  mean map size is reported next to both, and no map exceeds the cap. A v2 whose recall rises
  while precision falls is rejected even if it reaches 0.90.
- **No borrowed examples:** skeleton.v2's examples are about reading a topographic map, outside
  every golden and held-out domain. The recall judge's prompt (judge.v3) had examples from
  golden aims ("Prior, Likelihood, and Posterior", "shortage and surplus", supply vs demand
  curve, B cells); judge.v4 replaces them with map-reading and geography examples. A test
  fails if any current prompt, or the judge's or the rater's system text, contains a golden or
  held-out concept or alias (single everyday words under 5 letters, like "work", excepted).
  All baselines are rescored under judge.v4 before any comparison, and the matcher's labelled
  pairs are re-checked with it.
- **Judge calls count in the shared daily file in every run** (D-039): a local run's judge
  used an in-memory counter, so its hosted calls were invisible to the budget.
- **`--judge collect`:** the harness compiles without hosted judge calls (scores pending,
  summary recall withheld); `evals.rescore --mode record` then scores the report in batches.
  Used to re-record local cassettes while the day's quota is spent.
- **Order of measurement:** hosted run 2 measures fixes 1-3 alone (prompt v1) on the 7 aims of
  run 1, a paired before/after reported as "partial (7/15 aims)" (one day of quota instead of
  two for all 15). Fix 4 is measured on local first, then on all 15 hosted tuning aims.

## D-060 judge.v4 results; skeleton.v2 rejected on local; one matcher pair open (2026-12-24)
(IDs D-043 to D-059 are used on `m2-hobbies`.)
- **Rescored under judge.v4** (examples from outside golden aims), recall / precision / mean
  map size:

  | report | recall (v3 → v4) | precision | map size (max) |
  |---|---|---|---|
  | local skeleton.v1 (eval-smoke, 15/15) | 0.753 → 0.739 | 0.853 | 8.9 (14) |
  | local skeleton.v2 (15/15) | n/a → 0.717 | 0.910 | 7.3 (12) |
  | hosted run 1, partial (7/15 aims, 6 ready) | 0.644 → 0.672 | 0.501 | 7.8 (10) |

- **skeleton.v2 rejected as the default** under D-042's rule: recall falls (0.739 → 0.717)
  even though precision rises (+0.057) and maps shrink. Per aim it is mixed: it improves
  binary-search, compound-interest, supply-demand and pythagoras, and loses core concepts on
  big-o (14 → 6 concepts, recall 1.0 → 0.5), linear-regression, hash-tables and vaccines. The
  VERSIONS bump and the v2 cassette re-record are reverted; `skeleton.v2.txt` stays,
  selectable with `--prompt skeleton=2` for A/B. Report: evals/reports/eval-record-v2-local.json.
  Rejected: adopt v2 for its precision (the rule forbids trading recall for it); ship v2 with a
  higher minimum (a new prompt version, measured separately if fix 4 continues).
- **Matcher pairs 88/89 under judge.v4** (0 false matches): "Calvin cycle" vs
  "Light-Independent Reactions" (labelled same) is judged a broader category. judge.v3 accepted
  it only because its prompt carried a golden-derived synonym example. A judge.v5 adding a
  generic rule for alternative names with no shared words (example: citric acid cycle = Krebs
  cycle) gave the same answer and was reverted (no measured gain, and it would cost ~30
  requests to re-judge every report). The reading is defensible (some intro texts treat the
  light-independent reactions as wider than the Calvin cycle). In real scoring the golden
  concept carries the alias "light-independent reactions", so containment matches it without
  the judge. The miss can only lower recall, never inflate it. The pair label is not changed
  without Akul, and it is correct: Wikipedia's Calvin cycle article lists "light-independent
  reactions" as another name, so this is a judge error, not a label error. Rejected: more
  prompt edits aimed at this one pair (fitting the gate).
- **Consequence:** `make eval-smoke` (CI) fails on the matcher suite while this stands, so the
  local commits are not pushed until it passes. Next fix to try (needs ~35 requests to re-judge,
  so after hosted run 2 or on the next day's quota): give the judge each required concept's
  known alternative names from Wikidata (`also known as`) or a higher reasoning effort, measured
  on the pairs first.

## D-061 Hosted budget in tokens and neurons, not only requests (2026-12-24)
- **Problem:** hosted run 2 (fixes 1-3 on 7 aims) failed 5 of 7 aims: Groq's free tier for
  gpt-oss-120b caps 200K tokens a day (and 100 requests, 8K tokens a minute: Groq rate-limits
  page, 2026-12-24) and the judge.v4 rescore had spent them in 42 requests; Cloudflare stopped
  after 57 calls at its 10K free neurons (31,818 neurons per M input tokens, 68,182 per M
  output: Workers AI pricing page). The D-039 budget counted requests only. Run 2 is discarded,
  not reported. This also answers Akul's check of the 70-neurons-a-call estimate: about 175
  per call in practice (judge and compile prompts are larger than the call D-039 measured).
- **Change:** each hosted provider carries its daily limit in its own units with per-token
  weights (spec field 7: `200000` for Groq, `10000@0.031818/0.068182` for Cloudflare). The
  router adds each reply's prompt and completion tokens times the weights to a per-day counter
  in the shared usage store (file for evals, Redis for workers) and cuts the provider off at
  80% of either the requests or the units. A 429 that names a daily window (Groq "per day
  (TPD)/(RPD)", Cloudflare "daily" / 4006) marks the provider spent until the next UTC day
  instead of waiting 20 s and retrying. The harness's headroom (calls left) divides the units
  left by today's own units per call (first guess 3,000 tokens), so a run stops before the
  aims fail.
- **Capacity:** about 160K Groq tokens plus 8K neurons (about 45 calls) a day: roughly 4-5
  hosted aims a day with their judge questions, so all 15 hosted tuning aims take 3-4 days.
  Judge rescoring is planned into the same budget, after the compiles.
- Rejected: lowering judge batch size alone (fewer tokens a request, same tokens a day);
  reading Groq's `x-ratelimit-*` headers for the day's tokens (they report the minute's tokens
  and the day's requests only); a paid tier (hard stop: money).
- **Follow-up (2026-12-24, 07:52 retry):** the first run under D-061 still failed 4 of 7 aims
  in 5 s each. Cloudflare's daily refusal (code 4006, "used up your daily free allocation") is
  only in the 429's body; LiteLLM's message says "Error code: 429", so it looked like a minute
  limit. And with Groq's minute window full, the router went to Cloudflare, got refused and
  fell through to the (unreachable) local model instead of waiting for Groq. Now the daily
  check reads the body (`exc.body`, `exc.response.text`), and after marking a provider spent
  the call starts over, waiting for a provider that is only minute-bound. Checked against a
  real refused Cloudflare call (no quota used; account id and token redacted).

## D-086 Failure modes from different drafts are merged when only same-meaning words differ (Akul, run 2 review, 2026-12-25)
(D-062 to D-085 are used on `m2-hobbies`.)
- Akul: dedupe failure modes across drafts ("Confusing" vs "Swapping" P(A|B)/P(B|A)).
- Rule: two failure modes merge when their embeddings are close (cosine >= 0.87) AND every
  difference in wording swaps a word for one of the same meaning (groups: confusing/swapping/
  mixing/mistaking/misreading..., ignoring/omitting/forgetting/neglecting/overlooking/missing/
  skipping, effect/impact, computation/calculation; light stemming), or adds/drops an article.
  The first label stays; its own concepts come first, then the merged ones' (at most 5).
- It runs when the map is built, after the prompts that list failure modes, so recorded prompts
  and cassettes do not change (eval-smoke replays with 0 misses).
- On run 2 it merges 5 clear repeats (bayes "Confusing/Swapping", binary-search midpoint
  "computation/calculation", recursion "leads/leading", compound-interest "Omitting the
  effect/Ignoring the impact"); it keeps "Applying ... / Assuming ... works on unsorted data"
  apart (conservative).
- Rejected (both found by independent reviews): cosine alone (merged "lower/upper bound",
  "P(A and B)/P(B|A)", "demand/supply curve shift"; the 0.856/0.879 margin was fitted on the
  same data); a flat list of generic words (merged opposites: "Ignoring friction / Assuming
  friction", "by/in the sample size"); merging before the rubric prompts (changed every
  recorded prompt that lists failure modes, so recorded runs stopped replaying).
- Known limits: the cap of 8 applies before the merge, so a merged repeat does not free a slot
  (freeing it would change recorded prompts); a refill job rebuilds its prompts from the merged
  map, so a refill's rubric prompt can differ from the first compile's.

## D-087 Recall scoring: pending is unknown, and the smaller map is scored from the full map's decisions (Akul, run 2 review, 2026-12-25)
- Bug (Akul): run 2 quadratics showed recall 0.333 but recall without the added source
  concepts 1.0. Cause: in collect mode a judge question still pending was counted as a miss, and
  the smaller map was judged in a separate call over different candidate lists, whose answers
  were already recorded. Two further faults behind it: collect mode marked a whole batch
  pending when one item was new; a partial run still printed the sub-metric's mean.
- Fix: a pending decision is unknown, never a miss (the aim's recall is None and listed in
  `recall_pending_aims`; no mean over a subset); collect mode answers recorded questions and
  queues only new ones; the smaller map reuses the full map's decisions and re-matches only a
  concept covered through an added label, so it can never score above the full map; partial
  runs and rescoring show "partial (N/15 aims)", the pending count and both numbers; a pending
  matcher pair is neither a match nor a reject; old reports' pending-as-miss numbers are not
  copied as "before"; the judge log is appended per run, not overwritten.
- Rejected: OR-ing the two calls (first fix; a reviewer showed a clear "no" from one judge call
  could be overruled by a "yes" from the other).
- **Run 2 result (fixes 1-3, skeleton v1), all 30 decisions judged by gpt-oss-120b: partial
  (7/15 aims) recall 0.581**, 0 pending. Paired with run 1 under the same scorer: bayes,
  binary-search, recursion and compound-interest produced the SAME maps as run 1 (their recorded
  replies replayed: fixes 1-3 did not change their prompts), so only quadratics (0.833 -> 1.0)
  and newton-2 (1.0 -> 0.667) are new evidence: n = 2, no conclusion about fixes 1-3.

## D-088 The precision judge is checked on labelled pairs; precision stays unreliable until it passes (Akul, run 2 review, 2026-12-25)
- Akul: the precision judge rated golden essentials ("call stack", "recursion vs iteration")
  not intro and "Compound interest formula" irrelevant. Validate it like the matcher, fix the
  prompt, and add a sanity rule; treat precision as unreliable until it passes.
- Labelled set `evals/golden/precision_labels.jsonl`: dev = the 15 golden aims (all 84
  essentials, Akul's "Compound interest formula", 132 map labels the matcher linked to an
  essential, 45 negatives); check = the 10 held-out aims (53 essentials, 30 negatives),
  measured only for a final prompt, never tuned on. Golden essentials and Akul's example are
  approved by Akul's rule. The machine links and all negatives are DRAFT until Akul approves
  them; DRAFT rows are scored and shown but cannot pass the gate. A test checks every golden
  and held-out essential is in the set.
- Gate (`python -m evals.precision_check`): on approved rows accuracy >= 0.95 with no approved
  positive rated off-aim, AND accuracy on (approved) negatives >= 0.95 on its own, so a lenient
  judge cannot pass by rating everything good.
- Results on dev: precision.v1 90.4% (25 positives rated not intro, all on "intro" read as
  "first lesson"); precision.v2 (prompt: "intro" = what a typical complete first course covers,
  incl. derivations, worked uses, comparisons and named variations; rate the idea, not the
  wording; example from outside all test sets) 97.3%: golden essentials 84/84, negatives 44/45,
  machine links 126/132. **The gate does not pass yet** (negatives are DRAFT; the check split
  is not run). Of the 6 machine links still rated not intro, 5 look like matcher errors
  (e.g. "Continuous compounding concept" -> "exponential growth", "Euclidean Distance in Polar
  Coordinates" -> "distance between two points"): Akul decides.
- Sanity rule: a map label matched to a golden essential but rated off-aim is listed as a
  `precision_conflict`; any conflict, or a judge version not in `PRECISION_VALIDATED` (empty
  for now), makes `precision_reliable` false in every report.
- Known weaknesses (review 2): the negatives are mostly easy (biographies, other topics); the
  check split has no machine-linked labels; 46 of the local maps' labels are dev positives, so
  local precision under v2 (0.976, was 0.853 under v1) is partly measured on tuning data.
  Hard negatives taken from real maps would test leniency (needs Akul's approval).

## D-089 Three answer-key fixes after review 3, decided without Akul (Akul delegated, 2026-12-25 23:20 IST)
Akul: decide yourself; ask only for manual steps (CLAUDE.md rule C, replaced).
1. Aliases that caused the rejected links are removed from evals/golden/aims.jsonl:
   big-o "worst case" <- "upper bound" (Big-O is an upper bound on growth, not the worst-case
   input); supply-demand "shift of a curve versus movement along it" <- "shift in demand/supply"
   (only half of the idea); compound-interest "exponential growth" <- "interest on interest"
   (its one content word, "interest", matched "Interest Definition" by containment).
   Rejected: keep them and block labels one by one (treats the symptom; new labels like
   "Upper Bound" would be credited again).
2. Re-links after a rejection: "Compound Interest Concept" = "exponential growth" is rejected
   (same mistake again); "Calvin Cycle Process" = "carbon dioxide fixation" is accepted (the
   Calvin cycle is where CO2 is fixed). Rejected: reject both (would undercount a real match).
3. Rows 8-9 of 2A also become scoring overrides: "Derivation of quadratic formula" is not
   "quadratic formula"; "Prerequisite concepts for force" is not "force". Rejected: leave them
   (both are known wrong links that would stay credited).
4. A re-link that appeared after step 3, "Newton's second law statement" = "force", is rejected too
   (the statement of the law is not the idea of force).
The aims set is the golden dev set (not held-out, no hash); held-out aims are untouched.

## D-090 One label credits one idea unless it names several; review 4 fixes (2026-12-25)
- A label credits a second essential only if its wording names that idea too ("Discriminant
  and Root Types" covers discriminant and roots; "B Cells and Antibody Production" covers both).
  A label naming one idea ("Calvin Cycle Process") credits only that idea: D-089's acceptance
  of "Calvin Cycle Process" = "carbon dioxide fixation" is reversed. Rejected: allow any
  partial overlap (double-counts one concept). Enforced through overrides now; a general check
  in the matcher is follow-up work.
- "Newton's second law statement" is rejected for "net force" too, as for "force" (D-089).
- bayes alias "evidence" is removed (one generic word, the same flaw as "interest on
  interest"). Known leniency, not fixed today: containment compares word sets, so repeated
  words and stopwords collapse; the frozen held-out set has single-word aliases ("mole",
  "average", ...) that cannot be edited; they are recorded here, not changed.
- Known noise: the judge decides the same pair differently across runs (run 1 vs run 2:
  "roots" = "Discriminant and Root Types", "net force"), so run-to-run differences of one
  concept are not evidence about the prompt.
- Follow-up: review doubtful misses too, not only wrong credits ("Simple Interest Formula",
  "Law of Demand/Supply", "Effect of Rate").

## D-091 skeleton.v3 rejected on the local model (fix 4, 2026-12-25)
Rule fixed before the run (D-042): recall must rise, precision may fall at most 0.02, no map
over the cap of 15. Local qwen3-4b, current scorer, same 14 ready aims (photosynthesis partial
in v3): recall v1 0.716 -> v3 0.668 (fails); precision 0.975 -> 0.960 (passes, still unreliable);
map size max 11 (passes). Per aim: big-o 1.0 -> 0.167 (v3 dropped linear/quadratic/logarithmic
time for generic "Growth Rate", "Dominant Term"), vaccines 0.833 -> 0.167, compound-interest
0.2 -> 0.6, pythagoras 0.4 -> 0.8, modular-arithmetic 0.8 -> 1.0, quadratics 1.0 -> 0.833.
The vaccines drop is partly the matcher: the judge refused "B Cell Activation" = "B cells",
"T Cell Activation" = "T cells", "Antibody Production" = "antibody" ("not the thing itself"),
although Akul approved the same kind of link (2A). Crediting those, v3 ties v1 (about 0.716):
still no rise, so v3 is rejected and the hosted v3 run is not armed. VERSIONS stays skeleton 1.
Kept as evidence: evals/reports/eval-record-v3-local(.rescored).json; the local cassette
entries are discarded. Follow-ups: matcher pairs for "<cell/molecule> activation/production"
labels; rescore must judge follow-up questions raised by re-matching in the same run (it
failed once with JudgeMissError and needed a second pass); then a v4 that keeps named
special cases (linear/quadratic/logarithmic time).

## D-092 Ideas that consensus dropped are reviewed once and the essential ones recovered (2026-12-26)
- **Finding:** replaying the recorded drafts shows many missed essentials were drafted and then
  dropped, because only one draft named them or the drafts worded them differently (cosine
  below 0.85): "Likelihood", "Interest Rate", "Principal Amount", "Best Fit Line" / "Regression
  Line", "Search Interval Halving". skeleton.v2 and v3 could not fix a loss after the draft.
- **Decision:** after consensus and the source coverage check, one model call (`recover.v1`)
  sees the map and the draft ideas not in it (cosine below 0.85 to every map label and to each
  other) and picks at most 5 essentials, within the cap of 15 (D-042). The label and summary
  added are the draft's own. Best effort: a failed call keeps the map.
- **OPEN DEVIATION from FR-AIM-4 (Must), for Akul:** the SRS says "keep only nodes and edges that
  appear in at least 2 candidates". The vote is unchanged, but the final map can now hold ideas
  with one vote, and their edges and failure modes come from single drafts. The second check is
  by the same model that drafted them, so it is weaker than D-023's outside source. FR-AIM-4 is
  not met as written while this stands. The reviewer's
  verdict on changing the SRS is "not yet": trial and conditions in ADR-011.
- **Spike** (picks simulated on recorded maps, judge.v4; not a full compile): hosted partial
  (7/15 aims) recall 0.552 -> 0.833 (ceiling with every dropped idea 0.886), precision 0.883 ->
  0.909, map size 8.4 -> 10.9; local 15 aims 0.702 -> 0.777 (ceiling 0.824), precision 0.976 ->
  0.976, size 8.9 -> 10.8. Doubtful credits: "Python Recursion Limits" = stack overflow
  (hosted), and "simple interest", which flipped to a match on an unchanged label (local; judge
  noise). Without them: hosted about 0.805, local about 0.763.
- **Real hosted run (2026-12-26), partial (7/15 aims), 0 pending:** recall 0.552 (run 2) ->
  0.829; precision 0.883 -> 0.910 (unreliable); mean map size 8.4 -> 11.0, max 15 (cap 15). The
  drafts are run 2's recorded ones and every new credit comes through a recovered label
  (review 5). **In-sample:** the loss was diagnosed on these tuning aims; held-out not run.
  Without the doubtful "Python Recursion Limits" credit: 0.800. Still missed although offered:
  "Search Interval Halving" and "Time Complexity O(log n)" (it picked implementation steps).
- **Hosted re-run on the final code (8f64df1), 2026-12-26 evening:** stopped by the daily limits after 2
  of 7 aims (bayes 1.0, binary-search 0.6, as before); too few for a number. The 0.829 report is
  from 7d941b0, before the link and failure-mode fixes, which do not change the labels scored.
- **Real local run (2026-12-26), 15/15 aims ready, 0 pending, tuning aims (in-sample):** recall
  0.702 -> 0.777; precision 0.976 -> 0.980 (unreliable); mean map size 8.9 -> 10.7, max 15. No aim
  lost an essential. "Simple Interest Formula" = "simple interest" is judge noise (the label did
  not change); without it 0.763. ADR-011 condition C holds for local; hosted still needs all 15.
- **Acceptance** (D-042's rule, on real compiles): mean recall rises, precision falls by at most
  0.02, no map over the cap.
- **Cost:** hosted, 7 aims: 123 -> 157 calls (+28%), because each added concept also needs details
  and questions. ADR-007's local CPU limit (p95 22 min) was measured up to 13 concepts; maps
  now reach 15, so it must be re-measured on CPU before this is accepted.
- **Review 7 (independent), of 8f64df1:** the wording check ignored word order and joined reversed
  concepts ("P(A|B)" / "P(B|A)"), and split equal ones over hyphens and spellings. Fixed with
  tests, with the full-mode gap and a missing test. Two Newton links are still lost to different
  wording and use the fallback; a lost link is safer than an invented one.
- **Review 6 (independent), of the first fix a23393d:** 5 findings. Fixed 4: a sibling's link was
  carried over ("Determinants of Supply" -> "Price Elasticity of Demand", in no draft), so the
  wording must now match too; failure modes did not come back when the map had 8 (5 of 6 aims
  got none), now one per recovered concept on top; existing modes gain the recovered concept;
  concepts linked only to each other get the nearest link. Checked on the 7 hosted aims: every
  new link is in a draft or is the nearest-concept fallback. Open: filler edges from `repair`
  can outrank a draft's edge. The order is only as good as the draft's ("Likelihood" comes after
  the Bayes formula).
- **Review 5 (independent), 14 findings.** Fixed: recovered concepts were always linked after
  their nearest concept, so basics came after the ideas that need them; now the drafts' own
  prerequisites are used (nearest only when there are none, never closing a cycle); failure
  modes lost with a concept come back with it; a test that notes stay local in the new call;
  a log line when the list is cut; the figures and wording above. Open: the 0.85 repeat filter
  hides distinct siblings ("Determinants of Demand" / "of Supply"); the picks ignore part of
  the prompt; near-duplicates per map are not counted; upload headings use up the room; the
  judge stores "no decision" as a miss (0 cases so far); a rescored mean skips partial aims
  (see `ready`/`n`); learner maps cached before the change are still served; e2e recordings
  may not reach the new step. recover.v1 is frozen until the other 8 hosted aims are run.
- **Rejected:** clustering on cleaned labels or on label plus summary (offline on the same
  drafts: no recall gain on local, none or a loss on hosted); a lower clustering threshold
  (D-028); keeping every dropped idea (maps of 17-21 concepts, over the cap).

## D-093 Local details: smaller calls, usable concepts kept; timed-out maps end as failed (2026-12-26)
- **Finding (ADR-011 D, first run, FAILED):** CPU only, one map at a time, on 8ff2c84: compound interest
  13 concepts 20.8 min, linear regression 15 concepts 22.3 min, Big-O stopped by the 30-minute job
  timeout after 27.8 min. Limit: 22 min.
- **Times are wall clock.** The timer used CLOCK_MONOTONIC, which on this WSL2 machine ran 8% fast
  (100.6 s against 93.0 s by Google's and Windows' clocks; CLOCK_MONOTONIC_RAW was exact). It had
  printed 22.2, 24.1 and 30.0 min. `compile_timing` now uses the raw clock. The runs behind
  ADR-007 may be overstated too (not known); the 22-minute limit is unchanged.
- **Where the time went:** details calls of 6 concepts need about 1,700 tokens, more than the 180 s
  local timeout allows on CPU: 1-2 of them per map were thrown away (2.8-5.7 min). 28 of 71 recorded
  local details replies were invalid, most often because "essential" was left off some relations.
- **Decision:** (1) 3 concepts per details call on the local model, 6 on hosted as before. (2) In the
  first round, a partly invalid local reply keeps its valid concepts and only the others are asked
  again. An unmarked relation counts as not essential only beside a marked one; with nothing
  marked, the concept is asked again. The last round keeps the full repair call. (3) A cancelled or
  timed-out compile sets the aim to `failed` with a message; before, it stayed "compiling" for ever.
- **Effect on scores:** which concepts are in the map is decided before the details, so recall and
  precision do not change. Local eval recordings of the details stage must be made again.
- **Rejected:** compact one-line JSON (measured: the model wrote more facts, no time saved); marking a
  relation essential when the model marked none (a guess about what a learner must master);
  unwrapping quiz replies (saves 1 of 11); a longer timeout (ADR-007); a higher limit.
- **Result (run 2, CPU only, code d484e81):** linear regression 18.4 min, Big-O 19.6, binary search
  **20.9** (15 concepts each); compound interest 12.8 (13 concepts, not counted). Worst of 3 is under
  22 min, so ADR-011 D passes, narrowly: three samples are not a robust p95. Any added local
  model call needs a new measurement. The reviewer ran a disk search for 2-3 minutes during the
  binary search run, which can only have slowed it. Compound interest gained more (8.0 min) than the
  discarded calls explain (2.8-5.7); different replies probably account for the rest.
- **The limit itself:** 22 min was set from a 21.5 min run timed with the possibly fast clock. At 8%
  fast that run took about 20 min, less than today's worst. The limit is unchanged.
- **Review 8 (independent), 11 findings.** Fixed: a stop while saving, or a failed save, also ends as
  `failed`, and a sweep every 10 minutes ends aims "compiling" for over 45 minutes; a recovered
  concept no longer takes another concept's only failure mode or pushes out another recovered one; a
  6-concept call whose hosted provider is down is asked again in small calls, never on the CPU; a
  test that opted-out notes use the small calls; neutral message; the overnight script counts only
  complete maps, refuses to overwrite a report, is pinned to one commit and stops if a run
  leaves no report; these notes. Open: eval and e2e recordings must be remade before a push; replies recorded
  from Cloudflare can miss on replay when Groq is tried first; the later attempts of
  the overnight job help only if quota is left.
- **Review 8 re-check of f0a41b9:** no blocker or major; the overnight job may stay armed. Open, minor,
  fixed on branch `m1.5-fixes` (2026-12-27, not merged into `m1.5-recall` while that job is armed): a job stopped between saving a
  "partial" map and queueing its fill leaves the map unfinished for ever (queue the fill right after the
  save); the sweep uses wall time, so a laptop sleep can briefly fail a healthy job; the failure-mode
  swap tries only the first full mode.

## D-094 A check question with two right choices is dropped (2026-12-27)
- **Finding (Akul's own test, "Ramayana", local model):** "Which character is a main character?" offered Rama and
  Sita; only Rama was marked right. Recall does not measure this.
- **Decision:** when a question asks for one side of a stored relation and another choice has the same
  relation, the question is dropped. No model call, so no CPU time added. Negated questions are skipped.
- **Measured** on the 509 distinct questions of the maps in the dev database: 2 dropped, both truly unfair
  (both Ramayana); no wrong drop. The rule was written from these two cases, so this is not an
  independent test of how many it finds.
- **Not found by it:** "Which moral value is central?" (duty, loyalty, righteousness: relations worded
  differently), wrong keys ("Hanuman is not a main character"), vague concepts. A model check would find more
  but needs a CPU re-timing (ADR-011 D is 1.1 min under its limit), or runs on hosted only: open.
- **Rejected:** dropping near-identical questions with different answers (0 found in 509).

## D-095 Ten unseen aims from other kinds of subject (2026-12-27)
- **Why (Akul):** 15 science, maths and finance aims do not show that any typed topic works.
- **Decision:** `evals/golden/unseen_aims.jsonl`, 10 aims: two stories, three history, philosophy, cooking,
  photography, civics, technology, in real-user wording. Never used for tuning; scored only at checkpoints and
  reported on its own, next to the 15 tuning and 10 held-out aims, whose targets do not change.
  Akul has not approved the lists. The Ramayana is left out because its result was already seen.
- **Timing:** drafted before the key-terms fix was designed or tried; no unseen aim has been compiled. The
  lists were corrected from the review while that fix was being tried on tuning aims; the reviewer did
  not know about the fix.
- **Independent review: 25 findings.** Applied: every replacement list (double ideas split, aliases that
  gave false credit removed), the sources and their gaps, the hash, this entry, stronger tests.
  Open: (1) the recall judge is not validated on stories, history or philosophy: 20-30 labelled pairs on
  *other* such topics are needed, or every decision checked by hand, before a score is trusted; (2) the precision
  judge calls history "not relevant", so precision is not reported on this set; (3) the set is a
  little harder (6.5 essentials an aim against 5.6 and 5.3), so its mean is not like for like.

## D-096 Key-terms trial: two scoring fixes, and the rule for v3 written before its run (2026-12-28)
- **Finding:** hosted recall on all 15 tuning aims is 0.653 (0.642 under the reviewer's strict reading). Most missed ideas
  are never drafted by name, only folded into a heading.
- **Scoring fixes (independent review), applied to every compared set at once:** (1) a rejected link is also rejected in
  another word order or number ("Shift in Demand" / "Demand Shifts"); 3 more links are rejected ("Water splitting
  (photolysis)" = oxygen release, "Antigen Presentation" = antigen, "protective immunity" = herd immunity); (2) for a
  concept with a bracketed note, one label holding all the words outside the brackets is also shown to the judge, which
  still decides. (1) can only lower scores, (2) can only raise them. Known sets: hosted now 0.653, local now 0.777 and hosted
  v2 0.786 do not change; hosted v1 falls from 0.810 to 0.764-0.824 (questions open).
- **v3 (trial, not in the compiler), 2 calls as today:** the key-terms call also sees the voted map and names the
  members of its group headings; a term that at least one draft also names goes in first (glossary as a fourth voter); the
  picker adds at most 5 more from terms, drafts and source headings, core terms first.
- **Adoption rule, fixed before any hosted v3 run:** on the 15 tuning aims, hosted, two runs, 0 pending: the lower run's recall beats
  both today's map and a same-size control (`recover.v1`'s rules allowed to fill the same number of places); precision falls
  by at most 0.02; no map over 15. Then real compiles, a CPU timing run (ADR-011 D), an amendment of ADR-011 (more than 5
  added ideas, not all drafted) and Akul's explicit yes at the merge. Held-out last, once.
- **Condition added 2026-12-28, before the hosted run:** no more repeated ideas. Precision counts a reworded repeat ("Tectonic Plates"
  beside "Tectonic Plates Move") as relevant, so it can't see them. `dups.py` (sha256 1bec72ee3b39...) counts labels with the same words
  after filler and plurals: 1 pair in today's 15 hosted maps, 0 with v1 and v2; each v3 run may have at most 2. (Corrected the same day,
  still before the run: the first counter also matched "Law of Demand" with "Definition of Demand".)
- **First look at 10 development aims, local model, not judged (2026-12-28):** v3 takes repeated pairs from 0 to 7, the same-size control
  stays at 0; looser rewordings are not counted. By my reading, of 34 added ideas 17 repeat one already there, 6 split one (the chess pieces) and 11 are new; "Pawn
  Promotion", an essential, was pushed out. The recall bounds are too wide to compare (now 0.23-1.00, control 0.25-1.00, v3
  0.32-1.00). So v3 must not run on the local model as it is, including when the hosted quota is used up and the app falls back.
- **Development aims:** the 15 are used up for tuning, so v3 also needs about 10 new development aims before more changes.
- **Rejected:** v1 (one more call than today, doubtful credits); v2 (tuned on v1's misses, its extra rules did not work);
  showing the judge every label above the floor (a lenient judge could credit one heading for three ideas).
- **Trial script corrected before its first hosted run (2026-12-28, 4:15 PM IST; the run starts 5:35 AM IST on 12-29).** An
  independent review of the matching app code found that a glossary term could be added although the map already had the idea in
  other words ("Slope" / "How to Calculate Slope"), and that the aim's own name could be added. Both are now excluded in
  `spike3.py`; the copy from before is `spike3-before-review.py`. The adoption rule is unchanged. The saved local v3 results are
  from an older script and must not be quoted.
- **Hosted v3 run (2026-12-29), simulation on saved drafts, not real compiles.** Now 0.653, first control 0.628, v3 0.784 and 0.802; precision 0.911, 0.910,
  0.971, 0.972; largest map 15; `dups.py` pairs 1, 1, 0, 0; nothing pending. Strict (six doubtful credits removed from all sets, reviewer): 0.617, 0.593,
  0.773, 0.788. **The numbers are met, but v3 is not adopted, and "beats a same-size control" may not be claimed yet:** see the next point. 0.90 is not met.
- **The first control was unfair (reviewer):** it started from the maps after the source step (130 concepts), v3 from the voted maps (107), so it had 47 places
  and v3 used 70 and 73. **Corrected control, fixed before its run:** `control2.py`, same start as v3, candidates are all draft ideas and source headings,
  `recover.v1`'s prompt, up to the larger size of v3's two runs per map. One run. v3's lower run (0.784, strict 0.773) must beat it, raw and strict. If not, v3 is dropped.
  Strict, also fixed before the run: the same six credits are removed everywhere, and a fresh reviewer lists the doubtful new credits before seeing any
  total. Known small handicap: the control may waste a place on a repeat or the aim's own name, which v3 filters out; such picks are reported.
- **Fair control, result (2026-12-29, one run, 15 of 15 maps, nothing pending):** recall 0.631, precision 0.954, mean size 11.3. It filled 62 of its 74 places; one pick is
  the aim in other words ("Solving the quadratic equation", and it earned a credit) and about six repeat an idea (reviewer). Strict 0.606 (0.595 without that pick's credit). v3's lower run is 0.784 raw and 0.773 strict, so **v3 meets the adoption rule**, against this one run and in a
  simulation. The steps before adoption above still hold. **The strict check was not blind as promised:** the total was saved, and given to the reviewer, before the
  doubtful credits were listed. The gap (0.17) is far larger than the credits in doubt.
- **Also found:** about 8 of 70 added ideas are too advanced for a beginner and 6 to 8 are repeats that `dups.py` misses, so the judge's precision is too high. On the
  113 known pairs the judge has 2 false matches and 1 miss; the two feed no score here. v3 adds up to 6 ideas, mostly not from drafts: ADR-011 allows neither.
- **Before adoption, in order:** fair control; ADR-011 amendment; real hosted compiles on all 15; new development aims with a person reading the added ideas;
  blocked or fixed on the local fallback; CPU timing; Akul's yes; held-out aims once, last. Reviewer's guess for this route: 0.83 to 0.87, not 0.90.
- The scripts are in `evals/trials/keyterms-v3/` (text copies of what ran, local path replaced; `control2.py` before its run).

## D-097 Ten development aims from other subjects (2026-12-28)
- **Why:** the 15 tuning aims are used up (hosted scores 0.829 on the 7 aims a fix was developed on, 0.499 on the rest).
- **Decision:** `evals/golden/dev_aims.jsonl`: 10 aims in real-user wording, tuning allowed, hash pinned. The gate stays on the
  15 tuning and 10 held-out aims; nothing here replaces them.
- **How to report it:** only before / after with a same-size control, never beside the other sets' absolute scores. The set was
  written after key-terms v3 and may suit it; it has more aliases per essential than the other sets, so matching is easier.
- **Not unseen:** inflation, plate tectonics, the heart and public-key cryptography were compiled before (ADR-007), circuits is
  close to a seed aim. The judge's prompt uses "lithospheric plate = tectonic plate", an earthquakes essential, as an example.
- **Independent review: 14 findings**, applied before any of the new maps was read: 9 of 10 lists changed (three aims only
  slightly), aliases that gave false credit removed, references and gaps corrected, a stronger test. Open: "how the pieces move"
  (chess) is a group, so a map that lists each piece may get no credit; the Salt March has no page of its own among the
  references; a reworded copy of a checkpoint subject is caught only by a person.

## D-099 OpenStax is not a source for the app (2026-12-28)
- **Finding:** each OpenStax page says the book "may not be used in the training of large language models or otherwise be ingested into
  large language models or generative AI offerings without OpenStax's prior written permission"; most live books are also
  non-commercial (CC BY-NC-SA). M1.5's plan (assumption B) had taken CC BY 4.0 for granted.
- **Decision:** nothing is fetched from OpenStax for a compile, a prompt or an eval (Wikipedia pages that reuse its CC BY text stay). It is off the list of compile sources. The app never
  used it. The pages fetched to check this were deleted; none was sent to a model by the app or the evals.
- **Rejected:** using only the few CC BY books (thin coverage, the AI clause may apply there too); asking for permission
  (Akul's call, slow; possible later).
- **Wikipedia's own terms instead (measured 2026-12-28, no model, no judge):** the linked and bold terms of the aim's English and
  Simple English pages name 12 of the 29 essentials that today's hosted maps miss (strict word match), 10 of them in the top 40 by
  how often the page uses them: demand and supply curve, glucose, hypotenuse, remainder, congruence, antigen, antibody, reversible
  reaction, logarithmic time (binary search). Not there: slope, intercept, residuals, the named Big-O classes, buckets, exponential growth.
  So it can add to a glossary, not replace one: against v2's remaining misses it brings about 4 more. Kept as the next idea if v3
  falls short: offer the top terms to the picker as one more source, no extra call. Script: `wiki_links.py` in
  `~/.local/state/syncbud/keyterms/`. In-sample: measured on the tuning aims.

## D-100 Quiz options are shuffled by the app (2026-12-28)
- **Finding:** AI-written check questions were shown in the order the model wrote them. In the 1,797 recorded hosted questions
  (1,788 on this branch; about 1 in 7 written by the local model in hosted runs) the right choice is first or second 78% of the time and fourth 3%, though the prompt asks to vary it. Picking the top options
  could pass a concept. 'All of the above' also appears (10 questions), though the prompt forbids it.
- **Decision:** the order is shuffled when a question is made for a learner, fixed by the item's seed, so already saved maps
  are covered and an item always looks the same (a question already open keeps its old order until answered). New maps drop questions with a catch-all choice; in older maps it stays last.
- **Rejected:** a stronger prompt (already asked, ignored; changes every recording); shuffling in the compiler (misses saved maps).
- **Open:** the right choice is also the single longest in 46% of the questions (chance 25%), and over 1.3 times the next longest in
  18%. Needs a prompt or a filter with replacement questions, so it is tested with the next prompt change, not now.
- **After review (9 findings):** a question that points at a position ("the second choice", "Both A and C") is dropped from new maps
  and keeps its order in saved ones; written-in labels ("A: ...") are removed; a broken stored question is skipped instead of
  locking the concept; catch-all wording is matched on the whole choice; the answer to a question built from the graph is no
  longer listed under "Key ideas" above it. Open: a concept with fewer than 4 questions repeats one after showing its answer.

## D-101 Some AI-written quiz questions are wrong: finding, not yet fixed (2026-12-28)
- **Finding:** one reader (Claude) checked 60 random questions out of the 1,797 recorded hosted ones: 4 mark a wrong answer as right,
  7 have more than one right choice, 3 are loose. So about 11 in 60 (18%, 95% range 11% to 30%) could mark a learner unfairly. The
  recordings mix models, prompt versions and trials: for gpt-oss-120b alone, the main hosted model, it is 6 in 39 (15%). D-094's check is by wording only and
  misses these. Sample and labels: `docs/review/quiz-audit-2026-12-28.jsonl` (needs a second reader).
- **Not affected:** maths and code questions made and checked by the kernels.
- **Next (proposal):** a blind check. A strong model answers each question without seeing the marked answer, and may say "several are
  right" or "none"; a disagreement drops the question. Validate it on this sample first (it must catch most of the 11 and keep the
  good ones). It costs hosted calls (one batched call per few concepts), so it waits for quota after the v3 trial.
- **First trial, local 4B model, one answer per question (2026-12-28):** each choice is judged without the key, options shuffled; a question
  is dropped unless exactly the marked choice is called right. It catches 6 of the 11 unfair questions (2 of 4 wrong, 4 of 7 with
  several right), drops 4 of 46 good ones and 0 of 3 loose ones; about 2 s a question. Kept questions would be 5 in 50 unfair instead of
  11 in 60. Small sample, one labeller, no tuning. Answers: `docs/review/quiz-blind-local-2026-12-28.jsonl`. Next: the same prompt on
  gpt-oss-120b, which must do better than this; then replacement questions, so that a concept keeps at least 4.
- **Four questions per call (same model and sample):** catches 7 of 11, drops 3 of 46 good and 0 of 3 loose ones, so batching showed no
  cost in this one run (not confirmed later, D-104) and needs a quarter of the calls (about 12 for a map of 12 quiz concepts with 4 questions each; bigger batches untested).
- **Questions per concept:** a learner needs 4. For gpt-oss-120b (292 recorded concepts) 3% have fewer after D-100's filters. If a checker
  drops 17% of them it would be about 41%, by calculation with independent drops; writing 7 per concept gives about 2%. So the
  writing step must ask for 7 (schema maxItems 5 today) in the same change. Scripts: `docs/review/scripts/`.
- **Rejected:** the local 4B model as the checker without validation; hiding all quiz questions (concepts would lose their check).

## D-102 Whole-project audit: defects found and fixed (2026-12-28)
Claude read the API, compiler, kernels, worker, web app, deployment files and CI against the SRS. Each fix below was reproduced first;
tests: `test_audit_fixes.py`, `test_code_kernel.py`, `test_math_kernel.py`, `test_learning_store.py`.
- **Privacy (ADR-008):** the background fill of a partial map sent labels and summaries made from uploaded notes to the hosted model
  even without the learner's consent. It now follows the consent like the compile. The local database never had an aim with notes.
- **Kernel runner down:** connection errors were not recognised (HTTP 500 instead of "The checker is busy"); an answer sent at that
  moment was used up and lost; a question could be saved empty and block the concept for good. Now: 503, an unchecked
  answer stays open, a checked one shows its result even if the next question cannot be made, nothing empty is saved, old empty
  items are closed. A code concept whose check could not run stays "being prepared" (never cached); the fill first
  does what needs only the model, then checks the runner every 5 minutes, for a day at most per map, without using up an attempt.
- **Sandbox:** a program that prints without end filled the runner's memory (container killed at 1 GB). Output is now cut at 256 kB
  and the program killed (24 MB peak in the real container).
- **Repeated questions (FR-LOOP-8):** with 5 inputs, 8 of 10 code rounds asked an input again after showing its answer; 2 of 10
  rounds on combinations gave the same numbers twice. The runner now gets the inputs already asked and takes a new one;
  maths numbers are redrawn (up to 6 times). A traced run that calls the asked input (recursion) is not shown.
- **Marking:** the hint "3/7 or 0.43" would itself be marked wrong (3 digits are needed), now 0.429; `1` no longer counts as `True`;
  "-0 1/2" is minus a half; "8/11 / 2/5" has brackets; formulas read "4x³ - 2x", not "4*x**3 - 2*x".
- **Logins:** a clock stepping back a little made a fresh token invalid, and the web app then starts a new guest (progress lost); 60 s
  are now allowed. Probably also the cause of a rare 401 in the upload test.
- **Uploads:** a NUL or broken character failed the whole compile; some damaged PDFs gave HTTP 500 instead of a clear message.
- **Deployment (not deployed yet):** the API answered on plain HTTP too, so login tokens could travel unencrypted; now HTTPS only. The kernels
  pod lacked the image login the other pods have, so it could not start with private images.
- **Rejected:** a rubric question instead of 503 while the runner is down (it would replace an exact check by a judged one).
- **Open:**
  1. A guest token ends after exactly 30 days, even for an active learner (SRS: 30 days without activity). Belongs with M2 accounts.
  2. Behind k3s's load balancer the API may see one address for all visitors, so the per-IP limits would hit everyone together.
     Check at the first deploy (`externalTrafficPolicy: Local`).
  3. (Fixed in D-103.)
  4. Four questions but three question styles, so the fourth repeats a style (numbers can still repeat by rare chance, inputs only when all were used).
  5. (Fixed here: the developer link on Home is gone; the page stays at /dev/a2ui. The M2 branch still shows it until it merges this.)
  6. Quiz correctness (D-101) and concepts with fewer than four quiz questions (D-100).
  7. No limit on creating guest sessions or on starting concepts and answering (kernel runs).
  8. (Fixed in D-105.)
  9. FR-KER-6 counts cases, not different cases: 8 of 96 recorded code drafts have fewer than 5 different ones. Counting only different
     ones changes which concepts get quizzes, so it goes with the next re-recording of the evals.
  10. Two versions of a program that return `True` and `1` now count as disagreeing, so such a concept becomes a quiz (rare).
  11. A traced loop can still pass through the asked value on its way (only calls are detected).
- **Scoring:** `recall_met` could be true although an aim had failed (the mean covers ready maps only). It now needs every map ready,
  and reports name the aims left out. No saved report has a wrong flag. Two rescored
  reports leave one failed aim out of their mean (`eval-hosted-partial-2026-12-23`, `eval-record-v3-local`); where their numbers
  (0.583, 0.668) are quoted, the text says so.
- **Review:** 11 findings by an independent reviewer, then 7 and 5 smaller ones on the corrections. All fixed except item 8 and, in part, repeats
  (items 4 and 9) and traces of loops (item 11).
  Not checked: web tests, browser tests and evals on this branch (they need the app's containers; after the v3 run).

## D-103 An answer that cannot be read is asked again (2026-12-28)
- **Decision:** text that is not a number or value ("abc", "1/0") is no longer marked wrong. The kernel runner answers HTTP 400 with the
  hint, the API 422, the web page shows the hint, and the question stays open with no evidence stored.
- **Kept as wrong:** "raises ..." for a program that does not raise: it is a real answer. A decimal with too few digits, too.
- **Rejected:** a new "unreadable" field in the verdict (a schema change on every client for the same result).
- **Order of work (Akul, 2026-12-28):** only judging and hosted compiles wait for the quota; everything else runs in between.

## D-104 The quiz checker is built, switched off until the hosted model passes the sample (2026-12-28)
- **Built:** `compiler/quiz_check.py`: a second, blind look (D-101). With `Deps.quiz_check` on and a hosted model ready, a concept gets 7
  questions instead of 3-5; a question stays only if exactly its marked choice is called right. A question the reply skips is dropped.
  Hosted only, never the local model. If the check itself fails, the questions are kept as today and it is logged.
- **Off by default. The bar, fixed on 2026-12-28 before any hosted run:** `uv run python -m evals.quiz_check --hosted strong`, 7 questions a
  call, twice, with `--seed 100` and `--seed 101` (another choice order). Each run must answer all 60 questions, catch at least 8 of
  the 11 unfair ones and drop at most 2 of the 38 good ones; the report says `meets_bar`. Then the compile time (first lesson under
  2 minutes) and the quota per map (one check call per quiz concept) are measured before it reaches a learner.
- **Labels:** a second reader (another Claude agent, so not fully independent) judged all 60 without seeing the marked answers, the first labels
  or any model's answers. It agrees on all 11 unfair questions and 38 of 46 good ones. The other 8 "good" ones and the 3 loose ones are
  disputed: reported, not counted. The limit went from 3 of 46 to 2 of 38: stricter on the agreed
  questions, but drops of disputed ones are only reported, no longer limited. If every disputed
  question the second reader rejects is unfair, the unfair share is 20 of 60 (33%), not 11 (18%).
- **Rejected:** raising `maxItems` of RubricItems (it changes the prompt of every recorded reply; a separate schema does not).
- **Browser tests on the fixes branch (2026-12-28):** 10 of 11 pass, also the sandbox check and 8 database tests. The one failure (D-036) is
  old recordings: they are from 2026-12-23, before the D-092 step, so most of that map stays "being prepared". The e2e replies must
  be recorded again before the PR, once tonight's result decides the final prompts.
- **The checker on the local 4B model (2026-12-28, all 60 questions, first labels, one run each):** groups of 4: catches 4 of 11 unfair, drops
  2 of 46 good; groups of 7: 6 of 11 and 4 of 46. D-101's second trial had 7 of 11 and 3 of 46 with the same model and groups of 4. The
  reviewer's tests: another choice order alone moves the catch by 2, the prompt text by 1, leaving out the schema text by 3 (one run
  each, so hints only). With seed 101, one of the two agreed orders, it catches 4 of 11 and drops 9 of 46 good ones (up to 4 of them
  from one unreadable reply). The local model does not reach the bar. Reports: `evals/reports/quiz-check-local-b4.json`, `-b7.json`.
- **Review of D-102 to D-104 (12 findings, all handled):** concepts that need only the model no longer wait for the kernel runner; one check call
  per concept, so a failed call cannot bring back a rejected question; exactly 7 questions asked for, fewer than 4 left is logged;
  a readable wrong number ("2.5" for a whole number) is marked wrong, "3.0" is accepted; exception names are answers;
  the hint is shown next to the Check button.

## D-105 One open question at a time; questions that give themselves away come last (2026-12-28)
- **Double submit (D-102 item 8):** two requests at once could leave two open questions. `add_item` now takes a short lock per learner and
  concept and saves only if none is open and the learner's question count is unchanged; the slower request shows the question of the faster one, or
  makes the next one. Tested with 8 at once on a real
  database. **Rejected:** a unique index (a migration that would clash with the M2 branch's, and must first clean old rows).
- **The right choice is the longest (D-100):** 45% of 2,524 recorded questions with different texts, in all `evals/cassettes` (chance about 25%). New maps ask those questions last. On the
  606 recorded sets that start with a different question (the reviewer's count, without exact copies: 667 sets, 2,705 questions, same percentages) a round of 4 then has 39% of them instead of 44%: small, because most sets have only 3 to 5 questions. The 7-question
  prompt (D-104, still off) also asks for choices of similar length; its effect is not measured yet: the share should come near 25%, not 0%, or the longest choice becomes a clue that it is wrong. **Rejected:** dropping
  them (too few questions left); reordering saved maps (a learner in the middle of a round could get a question twice).

## D-106 Fewer AI requests per map: check questions for three concepts in one call, off until measured (2026-12-28)
- **Finding:** on the 15 recorded hosted maps an average map needs 22.9 requests, and 11.4 of them (half) each write the check questions of one
  concept. The quiz checker (D-104) adds one request per quiz concept: about 34. Our daily cut-offs are 80 requests on Groq and
  80 on Cloudflare, so by requests alone that is at most about 7 new maps a day against 4 to 5. Groq's daily tokens and Cloudflare's daily units
  (neurons) can bind earlier: at the 175 a call of D-061, Cloudflare stops after about 45 calls, which gives about 5.5 and 3.6 maps.
- **Built, off by default:** `Deps.quiz_batch` (up to 3 concepts a call, hosted only). A concept the reply leaves out or gives too few questions, or a failed
  call, is written on its own as today; a failed batch is not repaired (the repair would not fit Groq's 8,000 tokens a minute). By calculation: about 16 requests a map without the checker, 27 with it.
- **Before switching on:** on development aims, compared with single calls: the checker keeps at least as many questions per concept, no
  question belongs to a neighbouring concept, and no more concepts end with fewer than 4 questions; and tokens, neurons, seconds and failed
  batches per map are measured (batching saves requests, but few output tokens). Needs quota, after D-104's test.
- **Rejected:** checking several concepts per call (the D-104 bar is fixed at 7 questions a call); 4 or more concepts a call (over 3,000 tokens
  of output, and one failure costs more).

## D-107 Merge M1.5 in two parts; what the merge still needs (2026-12-28, plan approved by an independent reviewer)
- **Changed 2026-12-30: the PR goes without the recovery step (D-113).**
- **Decision:** open a PR "M1.5 part 1, target not met" with the recovery step and the audit fixes as soon as ADR-011's A to E hold. **Why:**
  finished work waits behind a score with no date, and the M2 branch drifts (13 files conflict). **Not a lower target:** 0.90 stays,
  `recall_met` stays false, M1.5 stays open.
- **Rejected:** waiting for 0.90 (no date); merging the audit fixes alone (they are built on the recovery code); putting key-terms v3 in the
  same PR (it needs new compiles, CPU timing and its own amendment).
- **C, before and after on the same 15 recorded hosted drafts:** `eval-hosted-norecover15.json` holds each map just before the recovery step (all 15
  "after" label sets equal the scored report). Judged from recorded answers only: before between 0.434 and 0.727 (26 answers pending on
  8 aims), after 0.653. On the 7 aims fully judged, recall rose on 6 and stayed at 1.0 on one, but
  **those 7 are the aims the step was developed on** (0.552 to 0.829). All 26 pending answers are on the other 8 (before 0.331 to 0.879, after
  0.499). **So C is not shown yet:** the top of the before range is above "after". **No "before" score may be quoted until the 26 are
  judged** (3 requests). Precision 0.908 to 0.911, but its judge has not passed its own check.
- **C on the hosted maps, the 26 answers judged (2026-12-29, 0 pending):** raw recall before 0.546, after 0.653; precision 0.908 to 0.911; largest map 15.
  `eval-hosted-norecover15.rescored.json`. **The raw figures contradict themselves:** the step only adds ideas, yet linear regression falls from 0.833 to 0.333
  and Big-O from 0.5 to 0.333. The judge credited broad headings on the smaller maps ("Simple Linear Model" for slope and intercept) and refused the same
  headings on the larger ones, 5 credits in all. Treated the same on both sides (a correction made after seeing the result): without the five 0.490 to 0.653, with them 0.546 to 0.708.
  **On the 8 aims the step was not developed on:** raw 0.54 to 0.499 (a fall, caused by those five), 0.436 to 0.499 without them, 0.54 to 0.603 with them.
  **C hosted: recall, size and 0 pending are met; precision is not shown yet**, because its judge has not passed its check (reviewer). The gain outside the development aims
  is small and uncertain: 3 new credits there. The two sides were not judged alike: Cloudflare answered 34 of 62 "before" and 10 of 61 "after" questions, and the five
  disputed credits came from it, so the map size is not proven to be the cause. Every link that ever got both answers (11 of 68 asked more than once), refused on both
  sides: 0.479 to 0.617 (8 aims 0.436 to 0.478); accepted on both: 0.546 to 0.722 (0.540 to 0.603). Differences under about 0.07 should not be trusted.
- **Precision for C, rule fixed before anyone fills in the sheet (2026-12-29):** a person marks the 45 added hosted ideas (`docs/review/recovered-ideas-hand-check.md`). An added idea
  counts as good if it is on topic and not a repeat. Ideas that were on the map before keep the judge's mark on both sides. C's own limit applies: mean precision
  after the step at least 0.888 (0.908 less 0.02). H's stricter 95% stays, for the SRS change. If it fails, the step is switched off before the merge.
- **Who marks the 45 ideas (Akul, 2026-12-30: "ask the reviewer to reply"):** a fresh reviewer agent, not a person. So this is an AI check and is always reported as one; it
  does not count as H's check by a person. Fixed before it ran: 12 known-bad ideas (repeats and off-topic) are mixed in, unannounced. The marks are used only if at least
  10 of the 12 are called bad. "Unsure" counts as bad. One run, first answer stands. The 0.888 limit above is unchanged.
- **C on the local model, current code (2026-12-29):** the step added 16 ideas on 4 of the 15 maps. Without them recall 0.755, with them 0.790; precision 0.973 to 0.975 (same
  unproven judge); no credit is lost anywhere. `local-d111-norecover.rescored.json`, `local-d111.rescored.json`. No new compile: the ideas were taken out of the same maps.
- **For every comparison from now on:** raw score first, then with all twice-answered links refused, and accepted. v3 against its fair control survives both (0.764 to 0.608, 0.795 to 0.699).
- **D: no longer valid since D-108, timed again and met on 2026-12-29 (D-111).** The argument was: carries over to `m1.5-fixes`: timed at d484e81, worst 20.9 of 22 min. Since then no local model call was added while
  `quiz_check` and `quiz_batch` are off (both hosted only). New local calls or v3 need a new timing.
- **C on the local model:** measured in D-092 (0.702 to 0.777). D-108 changed only exercises, but **D-109 can change
  which concepts are in a local map, so this must be measured again** before the PR.
- **The matcher pair check fails (3 of 105 wrong, 8 answers pending), so CI would fail. Diagnosis only, nothing changed yet:**
  1. "Calvin cycle" / "Light-Independent Reactions": the check calls the matcher without the golden aliases that scoring passes. With them
     it is right without asking the judge.
  2. "exponential growth" / "Continuous compounding concept" and "quadratic formula" / "Derivation of quadratic formula": the judge links them, but
     both are `scoring_override` pairs, which scoring always refuses. So no score is affected. The check tests the bare judge instead.
  - **Option 1, as first written, is rejected (reviewer):** sending all pairs through the scoring path would make the 19 refused pairs pass by
    definition. They are 30% of the 64 false pairs and the hardest ones, so that loosens the gate. Scoring only blocks the same words on the
    same aim, so a similar new label could still be credited wrongly.
  - **Option 1b (proposed):** pass the golden aliases for every pair, as scoring does (37 questions, about 4 requests). Take the 19 refused
    pairs out of the pass count and gate the bare judge on them separately, with its own fixed limit. Known costs: the main gate covers 94
    pairs, not 113; 8 pairs are then decided by alias wording alone and no longer test the judge; today's 2 misses are already known, so any
    limit is set after seeing them, and the PR must say so.
  - **Option 2:** a new judge prompt: every saved answer is asked again, days of quota.
  - **Option 3:** delete or relabel pairs: rejected, the labels are right.
  - Option 1b was **rejected** by the fresh reviewer on 2026-12-30; see D-114. (Its counts were off: at most 35 new questions, and 7 gated pairs decided by an alias.)

## D-108 A maths exercise only for an idea it is about (2026-12-28, found by the review of the browser recordings)
- **Defect:** the model picks a math family for a concept, and the compile only checked that the family's exercise can be generated. The local model picks
  one far too often. In the maps saved on the dev machine there are 59 different family and concept pairs, and the new rule keeps 3 (one of them from a
  test fixture). "Mantle Convection" was tested with a linear equation, "Exponential Growth Pattern" with a derivative. The kernel then proves the
  answer, so a learner could reach "Understood" without one question about the idea. Hosted maps: 4 of 175 concepts use a kernel, maths and code
  together (`eval-hosted-recover15-all.json`).
- **Decision:** `compiler/families.py`: a family counts only when the concept's **whole** name is its topic. The rest get quiz questions or, if none could be
  written, a simple question built from the map; their rubric comes from the essential relations (FR-KER-5). Strict on purpose: a wrong exercise is
  worse than a quiz. The first version searched for one word in the name; the reviewer showed it accepted "Plant Roots" and "Cell Differentiation".
- **Saved maps:** a misfit exercise is never asked again: an open one is closed, an answer sent from an old page does not count, and only quiz answers count
  towards "Understood" (`learning.oracle_of`). What a learner already understood stays.
  - **Maps served from the cache** (someone types a topic made before) show these concepts as "being prepared" while the background fill writes their
    quizzes. If the fill gives up, or cannot write a quiz, they open with a simple question built from the map instead of staying closed.
  - **Maps learners already have:** 105 of 105 such concepts on the dev machine have no quiz, so they ask that simple question, mostly the same one each
    time: a learner can reach "Understood" on one fact whose answer is shown after the first try (79 of the 105 have one essential relation).
    **To settle before public learners arrive**, with the seed job run once before any release (14 of 30 seed maps are affected until then). Typing the topic again gives a repaired copy. An automatic repair job was built, reviewed and **removed**: it could strand working maps and
    slow down new ones, and there are no public learners yet.
- **Seed maps are all made again** (`RULES` in their provenance): 30 seeds, about 20 min each on CPU, so about 10 hours or three nights.
- **Known limits of the name rule:** a bare "Derivatives", "Differentiation" or "Determinants" is taken as maths in any subject; "Mean of a Function" gets the
  average of a list. The reviewer tried 299 new labels: none that clearly names another subject was accepted. Some that fit are refused ("Bayes' Law",
  "Solving Two-Step Equations") and get a quiz.
- **Rejected:** asking the model again (it made the mistake, and costs a call per concept); matching the summary too (a passing mention fools it); a list of
  forbidden words (cannot keep up); a similarity threshold (not explainable, needs tuning); fixing only the missing `math_family` key (3 of 4 cases).
- **A replay now fails when a quiz is missing** (`no_quiz`), and the compile logs `quiz_missing`. Before, a missing recording passed unseen.
- **CPU time: ADR-011 D is not shown any more, and will probably be missed.** Each refused exercise is one more local quiz call, about 21 to 31 s. Estimate for the three
  timed maps: 21.5 to 23.3 min against 22 (they took 18.4 to 20.9). Two ways to speed up, to be measured: (1) write the quizzes of later concepts in the
  existing background fill, shown as "being prepared" (about half a day); (2) two concepts in one local call (about half a day, may lower
  quality). **Corrected in D-109:** (1) helps the learner, but cannot meet D, whose limit is for the full map.
- **Rule for the new CPU timing, fixed before it runs (2026-12-28):** one run of binary search, Big-O and linear regression; the worst time counts; no rerun
  to get a better number. Over 22 min, or a map that is not ready: D is missed. Fewer than 3 maps with 14 or more concepts: D is not shown.
- **Also seen (open):** new local quiz questions with wrong keys ("Middle Index": 1 to 5 keyed 4, its own explanation says 3), three versions of one question
  ("Compare Target"), and keys that repeat the question ("Search Range").

## D-109 Local compile over the limit after D-108: less wasted model time first (2026-12-28)

- **Measured (rule fixed before the run, D-108):** CPU only, 15 concepts each: binary search 25.8 min, Big-O 25.5, linear regression 25.8; the limit
  is 22. **ADR-011 D is missed.** `evals/reports/cpu-timing-d108.json`. The estimate in D-108 (21.5 to 23.3) was too low.
- **Consequence:** ADR-011 says the recovery step (D-092) may be merged only if A to E all hold. While D is missed, that step blocks the pull request.
- **Not all of the rise since D-093 comes from D-108 (reviewer):** refused maths exercises explain about 70 of 295, 245 of 350 and 315 of 445 s. The rest is
  not explained (other replies, more repairs, other commits, machine speed); the D-093 worker log was not kept. This laptop has 8 cores; a
  4-core machine, which ADR-007 names, would probably be slower.
- **The timing tool stopped at "partial"**; it now goes on until the map is ready and reports both times.
- **Where time was wasted:** repair calls after rejected replies took about 261, 194 and 174 s per map (from the gaps between log lines, so approximate).
  Code drafts took 205 and 213 s on two maps and gave no exercise.
- **Change 1:** `tidy_quiz`, `tidy_additions` and `tidy_skeleton` keep the right content of a local reply that is wrapped as a schema or points to
  "-1" for "none". The normal schema check still decides, and `compile.tidied` / `llm.invalid why=` are logged. All saved replies, hosted ones included:
  39 of 52 rejected but readable ones are saved, no valid one changes. Only local replies are tidied: 37 of 45 (reviewer's count).
  A quiz drops bad questions only while 4 remain; failure modes lose at most one entry besides empty ones, else the model is asked again.
- **Change 2:** the first code draft runs against its own cases before the second is written. If it fails there, the pair could never be accepted
  (48 of 52 valid local drafts fail there, reviewer).
- **Changes 1 and 2 are not enough (reviewer):** best case 22.7, 22.2 and 22.2 min. So three more, for the local model only:
- **Change 3:** the local details call no longer asks for rubric criteria (about 14% of its text; no learner sees them; `kernel_tasks` builds them
  from the essential relations). Own prompt `concept_details_local`; the hosted request is unchanged, so strong hosted recordings stay valid
  (28 local details replies inside older mixed recordings do not).
- **Change 4:** no repair call for a local code draft; the concept becomes a quiz. All 12 repaired first drafts in the recordings would fail their own
  cases (reviewer, by reading), so nothing recorded is lost. Later: 32 of 73 local drafts copy "(...)" as their signature from our own prompt.
- **Change 5:** a maths family that does not exist makes the concept a quiz instead of failing the whole details reply.
- **Expected now:** 20 to 22.5 min (reviewer's estimate, not measured): likely 21.4, 22.1 (Big-O) and 21.3. The worst map decides, so about an even chance.
- **These changes can alter which ideas a local map holds** (a tidied draft replaces a repaired one), so "C on the local model" in D-107 must be shown
  again: recall and precision on the 15 aims, compared with 0.777 and 0.98.
- **Known, not new:** about half of the valid local quizzes have only 3 questions while a round needs 4, so one repeats.
- **New timing:** same rule as in D-108. One run, same three aims, worst time counts. Not before the recall check.
- **Not chosen now:** showing the map before its quizzes are written. ADR-007 sets the 22 minutes for the "full map", so counting only the time to a
  partial map would change the target: Akul's decision, with an ADR.
- **Recorded again after these changes (2026-12-29), all 15 tuning aims, local model:** 15 of 15 ready, none without a quiz, all replays identical.
  `evals/reports/local-d109-unscored.json`. **Recall and precision are not measured yet:** 6 aims have unscored ideas (5 for recall, Le Chatelier for
  precision), 26 judge answers in all. Possible recall 0.710 to 0.828, probably about 0.777 (reviewer); even the best case is below 0.90. This is
  no evidence that ADR-011 C or D holds, and its seconds are no speed evidence (the app was running).
- **Fewer refused replies (43 to 10) does not mean a better model:** 24 more were tidied, so about 34 faults in 350 calls against 43 in 394.
  Exercises checked by a kernel fell from 5 to 3, failure modes from 122 to 120.
- **Quiz quality: no change seen** (30 questions before and after, one reader). Wrong keys remain: 6 numeric ones in modular arithmetic (7 before)
  and 2 in binary search; 77 of 159 quizzes have fewer than 4 questions.
- **Found by the reviewer:** `tidy_additions` dropped "Sorted List Requirement" although it is word for word one of the listed topics; the model had
  written -1 beside it, and the old repair call had corrected that.
  **Fixed:** a pick with -1 whose label is word for word one listed topic keeps that topic's number. Among all recorded replies this changes only
  that one, so binary search must be recorded again. Not chosen: matching similar wording (a guess), or always asking again (about 20 s).
- **One-line JSON for the drafts, tried and rejected:** same requests, one line instead of indented. Six drafts of Big-O and binary search used 480 to 700
  tokens instead of 680 to 1,060, but the Big-O drafts named 10, 10 and 14 ideas instead of 15 each. That could cost recall.
- **Expected CPU time, new estimate:** 21.5 to 23 min for the worst map (Big-O), at best an even chance. The one timing run is not used yet.
- **Scored (2026-12-29), 15 of 15, nothing pending:** local recall 0.790 (0.777 before), precision 0.975 (0.98 before), mean size 10.8. `evals/reports/local-d109.rescored.json`.
  The rise is one credit, "Compound Growth" as exponential growth, which is doubtful: without it 0.777. So **recall held, no gain claimed**; 0.90 is not met.
  Binary search was recorded again with its listed idea kept, and its case was put into the report by hand; the totals were then recomputed.

## D-110 A background fill that is stopped does not strand its concepts (2026-12-29)

- **Problem:** a fill job (D-036) ended by its 30-minute timeout or a worker restart left its concepts at "Being prepared" for ever, because jobs run once.
  Compile jobs got the same protection in D-093.
- **Decision:** a fill that is stopped, or whose save fails, queues its next attempt. After the last attempt it ends like any fill that gives up: maths
  misfits open with a simple question (D-108) and the map says how many concepts could not be prepared. A fill that was already saved is not
  repeated, and a stop while waiting for the exercise runner uses up no attempt (D-102).
- **Not chosen:** letting ARQ repeat the job by itself (`max_tries` above 1): it would run again beside our own attempts and their waiting times.
- **Still open (reviewer):** a worker killed outright (power cut, out of memory) runs no clean-up. Redis keeps nothing on disk, so `make down` or a Redis
  restart loses a queued attempt. If the database is still away during the clean-up, nothing is queued either. A sweep that queues forgotten
  partial maps again would cover all three. A fill saves only at its end, so one that needs more than 30 minutes starts from zero each time. A second stop during
  the clean-up queues nothing.

## D-111 Local details: two to four facts, and the first fact is the essential one when none is marked (2026-12-29)

- **Why:** the CPU limit (D-109). Big-O notation, the slowest map, writes six facts for most ideas; most other local maps have two or three.
- **Change 1 (corrects a rejection in D-093):** a local concept with no mark at all gets its first fact marked essential, instead of being asked again. D-093 called
  this a guess, but `_relations` already did the same for a concept whose facts are all marked "not essential" (7 of 637 usable ones). Only a mix of "not
  essential" and unmarked is still asked again. It saves 54 of 84 rejected concepts in 234 recorded replies.
- **How good is the first fact?** The reviewer read all 56 unmarked concepts: about 48 first facts are fine, in 5 a later one matters more, 1 is trivial, 2 are wrong.
  That the first fact is marked in 630 of 637 usable concepts is weak evidence: it shows a habit of the model, in other concepts. Good enough for a fallback.
- **Change 2:** the local details prompt asks for 2 to 4 facts, not 1 to 6 (`concept_details_local.v2`). Hosted requests are unchanged.
- **Measured before adopting (28 recorded requests, 6 aims, 73 concepts, same model):** usable 67 before, 68 with change 1, 72 with both; output tokens 12,685 to
  9,841 (-22%). At 9 tokens/s: Big-O about 1.4 min less, binary search 0.5, linear regression 0.1. Worst map now 20.5 to 22.5 min (reviewer's estimate, not measured).
- **Cost:** essential facts per usable concept 1.40 to 1.19 (Big-O 1.9 to 1.6); all facts 237 to 183, so later hobby mapping has less to work with. 59 of 72 concepts now
  have one essential fact (46 of 67 before): their "Key ideas" list is empty while a fallback question (built from the map) asks that fact. The first-fact rule is needed for 10 of 73 concepts, not 1.
  Some content is lost (O(1) "independent of input size", y = mx + b, memory B cells), some is clearer (O(n), O(2^n)), and two new facts are wrong. No blocker (reviewer).
- **The 73 are 68 different concepts:** five were asked twice, because retry calls are among the 28.
- **Change 2 without change 1 is not acceptable:** usable concepts fell from 67 to 62.
- **Also measured, no gain:** 4 or 6 CPU threads instead of the default (8.7 tokens/s against 9.4). One-line JSON for the details: 83 of 129 concepts usable against 112
  (stopped after 50 of 70 replies), so rejected, as in D-093.
- **Recorded again (2026-12-29), all 15 aims:** 15 of 15 ready, none without a quiz, all replays identical, the same labels in every map, so recall 0.790 (0.777 without one
  doubtful credit) and precision 0.975 as before. `evals/reports/local-d111.json`. Exercises checked by a kernel 3 to 4; unfair quiz questions found 6 to 2.
- **Output tokens of the three timed aims:** binary search 9,786 to 8,930, Big-O 10,004 to 8,877, linear regression 8,251 to 8,193. The maps timed at 25.5 to 25.8 min
  (D-108) wrote 14,662, 11,676 and 10,830. Scaled by tokens only: 15.7, 19.4 and 19.5 min. This is no measurement: a new compile draws other drafts.
- **CPU timing, the one run (2026-12-29, 10:04-10:54 PM IST, code 5663926, rule fixed in D-108): MET.** CPU only, live Wikipedia, 15 concepts each, none without a quiz:
  binary search 15.7 min, Big-O 17.8, linear regression 16.4; the limit is 22 and the worst map counts. `evals/reports/cpu-timing-d111.json`. Before D-109 and D-111:
  25.8, 25.5, 25.8. The estimates (20 to 23) were too high. One run on one 8-core laptop, and no statistical p95. ADR-007 names a
  4-core-class CPU: that speed is not shown. "Without a quiz" means no stored question at all, not that the questions are good.
- **Before the run (reviewer):** the job's verdict now counts a map with a missing quiz as missed; it did not before.
- **Browser recordings made again:** 19 new, none changed; 11 of 11 browser tests, sandbox and database tests pass, golden sets pass in replay.
- **Open: wrong quiz keys (reviewer, mostly older than this change):** all four "Middle Index" keys; the slope of (2,3) to (6,9) keyed 2 (it is 1.5); a "misconception" about
  O(n) that is true; "Adding two numbers" also right for constant time; many quizzes ask one question three times. See D-101, D-104.

## D-112 Code, not the model, decides plain calculations in quizzes (2026-12-29)

- **Finding:** in 2,035 recorded local quiz questions, 50-odd are plain calculations ("What is 10 mod 3?", a middle index, a slope between two points), and in about half of
  them the wrong choice is marked right (10 mod 3 as 2, a middle index of 4.5). A learner with the right answer is told it is wrong. One recorded quiz offers only the
  letters "A", "B", "C" (reviewer), and several offer one number twice ("5" and "5.0").
- **Decision:** code works out whole questions of these known forms. If the right number is offered, it becomes the right choice and the explanation shows the sum; if not,
  the question is dropped. Letter-only questions are dropped; a repeated number is offered once. Everything else is left alone. No model call, so no time cost.
- **Middle index:** rounded down to a whole index, as the usual definition of binary search does.
- **Review fixes (same day):** the first version read any two numbers as a start and an end and searched for a slope anywhere in the text, so "starts at index 2 and has
  9 elements" or "rounding up" would have made a right key wrong. Now only fixed whole wordings count, a negative left side of mod is left alone, a rounded answer (0.33)
  is left as written, and equal numbers are merged only in these calculations ("5" and "5.0" differ in a Python question). The reviewer checked by hand all 29 recorded
  questions the first version changed: all correct. A real question with exactly the choices A, B, C (vitamins) is dropped too; accepted, as such questions are rare.
- **Not covered:** other wrong keys (D-101, D-104), other kinds of sum (Pythagoras, load factor, probabilities), and calculations inside a longer question.
- **Rejected:** dropping every such question (half are right, and quizzes are short already); asking the model again (it makes the same mistake).

## D-113 The recovery step is switched off: ADR-011 C failed on precision (2026-12-30)

- **Check:** the 45 ideas the step added to the 15 hosted maps, marked by a fresh reviewer agent (Akul: "ask the reviewer to reply"), by the rule in D-107, committed before the
  run. An AI check, not one by a person; from the titles only. It called all 12 planted bad ideas bad, so its marks are used.
- **Result:** 12 of 45 are bad: 4 clear (3 repeats of what the map has, and "Determinants of Supply", which the reviewer called a close call) and 8 unsure. Mean precision
  0.908 without the step, **0.864 with it; the limit is 0.888. C fails.** Counting only the 4 clear ones it would be 0.911 and pass, so the result rests on the 8 unsure
  ideas. The rule said before the run that unsure counts as bad, so it stands. Files: `evals/reports/idea-check/`.
- **Decision (ADR-011: "if C fails, the step is switched off before the merge"):** `Deps.recover` is off. Learners do not get it; evals can turn it on (`--recover`).
- **What this costs:** the numbers without it are the ones to report: hosted recall 0.546, local 0.755 (0.653 and 0.790 with it). The 0.90 target is unchanged and still open.
  Compiles make one call less, so D's time limit is not made worse. FR-AIM-4 is no longer broken by this step.
- **Review (2026-12-30): switching off is right, numbers reproduced.** C fails if 5 or more of the 8 unsure ideas are bad and passes with 3 or fewer. The planted ideas were easy: they
  show the marker is not too lenient, not that it is not too strict. Maps already stored keep recovered ideas (only this laptop has any; `main` never had the step);
  `RULES` is raised, so seed maps are made again. Eval reports now say whether the step was on.
- **Next:** v3 key terms (D-096) stays the main route. Its added ideas must pass the same kind of check, with a repeat filter first.
- **Rejected:** a second reviewer or a softer reading of "unsure" (a rule changed after its result); removing the code (a better filter may make it worth another trial).

## D-114 The matcher pair check stays at zero errors; a known failure passes only by name (2026-12-30, decided by a fresh reviewer)

- **Why not option 1b (D-107):** any limit above zero on the 19 overruled pairs, set after seeing 2 failures, loosens the gate.
- **Rule, fixed before the new questions are asked:** (1) all 113 pairs in one gate, now with the golden aliases, as scoring calls the matcher; 0 wrong, 0 pending.
  (2) A pair that an alias decides no longer tests the judge, so the judge is asked again without the alias; 0 wrong. (3) The first answers stand: no asking again,
  no relabelling. (4) `evals/golden/matcher_known_failures.json` lists wrong answers accepted by exact gate, aim, concept and label. **It was empty, and only Akul could
  add to it; a reviewer to whom Akul delegated the question then added four (ADR-012, below).** Any other wrong answer fails, and so does an accepted one that comes right, until it is taken off the list.
- **Expected:** "quadratic formula" / "Derivation of quadratic formula" stays wrong in gate 1 and "Calvin cycle" / "Light-Independent Reactions" in gate 2, so the check stays red
  until Akul decides or the judge is repaired (a new judge prompt means judging every score again).
- **What a report must say:** "X of 113 right; known failures: names", never just "passed". Both false matches are real judge errors: scoring blocks those exact links, but
  a similar new label could still be credited and raise recall. CI replays recorded answers, so it sees a worse judge only after a new recording.
- **Result (2026-12-30, 33 new questions, 3 requests, first answers): 110 of 113, still red.** "Continuous compounding concept" is now refused, but two new false matches came: "shift of a curve
  versus movement along it" / "Shifts in Demand" and "oxygen release" / "Water splitting (photolysis)". All 3 false matches are overruled pairs. Judge alone: 6 of 7, "Calvin cycle" missed.
- **Repair or not (fresh reviewer, 2026-12-30): no repair before the "part 1" PR.** Keep judge.v4, ask Akul to accept the four wrong answers by name; a no means the repair comes first. A real
  repair (one candidate per question, one provider, 3 votes, 120 new pairs labelled without the judge's model family, two drafts at most, one unseen run) takes 195 to 235 requests,
  3 days or more. **It must happen before any score decides something** (v3, the 0.90 target). The gate asks one candidate per question while scoring shows up to 5, so it does not test the scoring format.
- **Accepted for this PR by a fresh reviewer (2026-12-30; Akul delegated: "ask reviewer"): ADR-012.** Exactly four names; Akul confirms at the merge. Until the judge is repaired
  the recall scores decide nothing, v3 included.
- **Also known, not in CI:** v4 misses at least "Killing of the King" and "Camel Caravans" in the story pairs (`matcher_pairs_stories.jsonl`).

## D-115 Repairing the recall judge: the procedure, fixed before any call (2026-12-30, designed by a fresh reviewer; starts after the part 1 PR)

- **Why:** judge.v4 fails its pair check (D-114) and credits similar mistakes in scores; ADR-012 says its scores decide nothing until this is done.
- **judge.v5:** one candidate label per question, the same format in the pair check and in scoring; general rules only, nothing taken from failing pairs or golden aims. A concept with
  two parts is asked as whole, part A and part B; code combines the answers. Groq only, temperature 0, low effort, no other provider.
- **Votes:** three, in differently shuffled batches; 2 of 3 wins; a missing answer counts as "no". The saved answer's key holds the vote, the provider and the format.
- **Development pairs:** all 166 existing ones; none of them is unseen any more. At most two drafts of the prompt.
- **Unseen pairs:** 120 new ones, 60 same and 60 not, embedding score 0.60 to 0.95, from the development maps and new subjects, never from held-out or unseen aims. Two labellers from
  different model families, neither gpt-oss nor the author of v5. A fresh reviewer agent, not Akul (Akul, 2026-12-30: "ask the reviewer"), marks 30 without seeing any answer; it is reported as an AI check,
  so no person has checked these labels. Disagreements are close calls, reported. Frozen by hash.
- **One unseen run, first answers stand. Pass:** at most 2 of 60 false matches, 4 of 60 misses, 5% split votes, and no more errors in all than v4 on the same pairs.
- **Stop:** the unseen run fails, or draft two is no better than v4 on the development pairs. Then v4 stays and its scores keep deciding nothing; no v6 on these pairs.
- **After a pass:** score the hosted, local, v3 and fair-control maps again. A v4 score and a v5 score are never compared as progress; both are shown for the same maps, and v5 is
  published even if it is lower. The zero-error gate of D-114 stays, and ADR-012's list is emptied.
- **Cost:** 195 to 235 requests, 3 days or more of free quota. **Main risk:** fitting to known pairs; only the unseen pairs guard against it.
- **Open:** the free, non-gpt-oss second labeller is not chosen yet.

## D-116 M2 screens: fixes from the delegated look review (2027-01-01)
- **Context:** Akul delegated approval of the M2 look to a fresh reviewer agent (an AI check, not
  a person's). Verdict: approve after fixes, on the 2026-12-24 screenshots and the merged code.
- **Found:** the picker's "Search for any hobby" only filtered the built-in chips; the web app
  never called `/v1/hobbies/search`, so FR-HOB-3 was not met on screen although the API was.
- **Choice:** built-in chips still match at once; 250 ms after the last key the server is asked,
  and results show label and description. A late answer for an older query is dropped. When the
  search is down or incomplete the page says so, and adding by name always works. Browser tests
  use fixed results, so CI never calls Wikidata.
- **Also:** plain wording for notes privacy, live updates and the map hint; state words on map
  nodes (DESIGN.md); a sideways-scroll hint on phones; the "being prepared" notice stays in view;
  a border on unfinished progress segments; 40 px chips; readable search placeholder.
- **Kept:** desktop step actions stay unpinned (D-068: pinned, they covered chips).
- **Rejected:** replacing the built-in match by the server's (slower, and nothing when offline);
  a recorded Wikidata reply inside the API for the browser tests (more code for the same check).
- **Code review (fresh agent):** 4 must-fix, 5 should-fix, all acted on. Two items may share a
  name: the same hobby now means the same Wikidata item when both are known, else the same name
  (page and server). While the first one is still being looked up, the page asks to try again.
  Results are cut to 80 characters, the most a hobby name may have. Limits and errors use plain
  words. The map notice goes away once the concept is ready, or with OK.
- **Kept:** the notes setting keeps its SRS label; only the notice above it changed (ADR-008).
- **Recheck (second fresh agent):** my fix made "Still looking up…" appear forever for a typed
  name the server already had; fixed, and the guest-to-account merge follows the same rule.
- **Final look check (third fresh agent, all 44 new images): approve after fixes.** The preview
  and versus screens promised lessons matched to the hobby, which starts in M3; they now promise
  only what happens ("plain examples until we have a checked match"). The no-aim preview no
  longer says a map opens. Not changed, to watch in the usability test: on desktop, Next can be
  below the fold on the category and favourites steps (D-068).
- **Open:** with several categories chosen, a Wikidata result is filed under "Something else".
  After a page reload, and only until the first hobby is looked up, a look-alike with the same
  name shows as already picked (the picked item is not stored before the lookup).

## D-118 Hobby search identifies itself and pauses when asked (2027-01-01)

- **Found:** Wikimedia's 2026 limits allow 10 calls a minute without a contact in the User-Agent and 200 with one (mediawiki.org, "Wikimedia APIs/Rate limits"). D-062 gave the contact line to
  the workers; the api, which makes the hobby search's calls since M2, never got it, so one person typing could use up the limit.
- **Decision:** compose passes `SYNCBUD_HTTP_USER_AGENT` to the api too, and a test checks all three services. After a 429, a 503 or a "busy" reply the search pauses its
  calls, for everyone, for the seconds asked (at most 60; 5 if no number is given), and shows the built-in matches with the "partial" notice. One try per search. A reply later than the 1 s
  budget still fills the cache or sets the pause; equal searches share one look-up, and at most 20 run at once. Without the variable set, the limit stays 10 calls a minute.
- **Rejected:** a built-in contact (it would speak for whoever runs the app); a longer typing delay (slower for everyone, and not needed at 200 a minute).

## D-127 The app and its waiting jobs come back after a reboot (2027-01-02)

- **Problem, seen on the development laptop:** after a reboot only the api and the two workers started (`restart: unless-stopped`, D-029); the database, Redis, the exercise runner, Ollama and the web page did not,
  so the three restarted for ever. And Redis keeps nothing on disk: a map still "queued" stayed so for ever (the sweep of D-093 ends only "compiling" ones), and a partial map lost its fill (open in D-110).
- **Decision:** every service restarts unless it was stopped by hand. A sweep at worker start and every 10 minutes queues a map again when it has waited 5 minutes and ARQ has no job for it: only while fewer than 2 jobs are queued,
  2 minutes later (the model starts up first), 3 times a map, then the usual "could not be prepared" or "failed" message. The count is kept in `compile_jobs`, so no new column.
- **Not chosen:** saving Redis to disk (a second copy of the truth, and a job of a killed worker would still be lost, as jobs run once); repeating a map that gave up (its attempts are used).
- **Still open (D-110):** a fill saves only at its end, so one that needs more than 30 minutes starts from zero each time.
- **Review (9 findings, all handled):** seeds look "queued" while their own job compiles them and were queued a second time; a job that ended during the sweep was compiled again and then marked "failed"
  (the map is read again, and a compile runs only from "queued"); a partial map with nothing left to fill becomes "ready"; no sweep when the worker plays recordings; old maps cannot pile up after a long sleep; one
  sweep at a time; one broken map does not stop the rest.
- **Recheck:** fills that only wait for the exercise runner no longer count as work in the queue; a fill that gave up during the sweep stays so.
- **Known:** a worker killed outright while Redis lives on can leave its job keys for up to about 5 hours; two of them hold the sweep back that long. Docker retries a service that fails for good for ever (`make logs` shows it). Two copies of the app that were both running come back together and fight for the same ports: stop one with `make down`.
  Existing containers get the new setting at the next `make up`.
- Numbers D-118 to D-126 are on other branches.

## D-128 A hobby whose lookup a reboot lost is looked up again (2027-01-02)

- **Problem:** found while merging D-127 into M2: a hobby added just before a reboot said "Still looking up" for ever, as did one whose "Go deeper" was lost. The hobby schema jobs were also named "fill:...", like the
  jobs for maps, and would have held back the sweep for lost maps; they are now "schema:...".
- **Decision:** the same kind of sweep for hobbies, at worker start and every 10 minutes: waiting for 5 minutes, last changed within 30 days, no job, 3 times a day, each with the job's own 3 tries. Maps
  and hobbies share one sweep, maps first, and the limit of 2 jobs in the queue (in a Wikipedia outage two retrying hobbies can delay lost maps until their tries end). New columns (migration 0008) keep what the learner asked for: `picked_qid`, the search result chosen, or a second lookup by name could pick another "Python"; and
  `asked_for`, the words, as the label can be renamed meanwhile.
- **Not chosen:** marking a hobby "not found" after some tries (an outage is not "not found", FR-INT-10).
- **Review (6 findings, all handled):** a lost "Go deeper" on an old hobby was missed; a lookup that ended during the sweep was repeated; a renamed hobby was looked up by its new name; two missing tests; one limit for
  maps and hobbies together. **Known:** hobbies added before migration 0008 have neither column and are looked up by their label.
- **Helps later:** the open point of D-116 (after a reload, a look-alike with the same name shows as picked) can now be solved with this column.

## D-130 Plain Teach: a worked example with two predictions (plan, 2027-01-02)

Needed under every option of D-129 (branch `m3-plan`), and the base for a hobby example later. No hobby text and no comparison in it.

- **What the learner sees:** opening a new concept starts stage TEACH (not straight to questions): one worked example, step by step. At two steps the learner first predicts the value; the server checks it and only then shows that
  step with its reason. Buttons: "Check", "Show me" (counts as a miss), "Let me try" (always there, goes to the questions) and, at the end, "Another example". Then TRANSFER as today. BUILD and PROBE come with M4.
- **Maths (12 families):** a new kernel action `walk(family, seed)` returns the prompt and 3 to 5 steps {say, ask?, answer_kind, answer, why}; exactly two have an `ask`. Texts are fixed templates, numbers computed. The
  last value must equal `solve()` for the same numbers. No AI writes any of it.
- **Code:** the traced run that exists today, cut at two points; the question is the value of one variable after the marked line, or what the call returns. From the recorded trace only.
- **Concepts without a kernel:** no teach example yet, straight to the questions as today. A model-written lesson would be unproven; reusing the quiz questions would give their answers away before Transfer.
- **Readiness (FR-LOOP-3)** = mean(share of predictions right, share of steps opened). From 0.7 the main button is "Let me try"; below it "Another example" is the main button and "Let me try" stays. Two examples at most are pushed.
- **Predictions do not count towards UNDERSTOOD** or the score now: PROMPT 5.7 gives them 0.25, and the weighted score is M6's work. They are stored with the lesson.
- **Nothing leaks:** answers and later steps are not sent to the browser before the prediction is checked. The example's numbers are never used for a question on this concept afterwards.
- **Storage:** migration 0009: stage 'TEACH', and a `lesson` JSON column on `concept_state` (seed, example number, given answers). Concepts already started stay in TRANSFER.
- **Screen:** catalog components PredictionCheck (SRS 8.2) and TraceStepper, plus one new WorkedSteps list; each schema-validated, keyboard operable.

**Pre-mortem, each with a fast test:** (1) templates wrong for odd numbers (negative, zero, equal values): property test, 300 seeds per family, last step = solve(), no step gives the next prediction away. (2) Traces
without a good place to ask (very short, recursion): count over the 30 cached reference programs; below 90% usable means rethink. (3) The lesson delays learners who know the topic: "Let me try" visible without
scrolling on a phone. (4) Double taps or two tabs: a prediction is taken once per step. (5) Kernel down: the concept opens with its questions as today, not an error.

**Changes after the plan review (they win over the text above):**
1. Code: a value is read from the next event of the **same call** (frame depth is recorded), never from the `line` event itself, which fires before the line runs. Cut-off or unreadable values and runs cut at 200 steps are not
   used; the question names the pass of a loop.
2. Numbers: a code example is only made while 4 unseen cases stay for the questions (at most one example otherwise); cases that a recursive trace shows are counted as seen. Maths examples count as asked numbers.
3. Kernel down while a concept is opened: the stage stays NEW, nothing is saved, the learner can try again (503 as today).
4. Each maths family gets the variant that has two real predictions (independent events: "at least one"; median: an even count), dull numbers are drawn again, and tests compute **every** step value a second way.
5. TEACH shows as "in progress" on the map; `view()` makes no question during TEACH; new actions and the stage go into the API schemas; a prediction is stored with a once-per-step atomic update.
6. Every change of stage is logged as an event (FR-LOOP-1).
- "Show me" does not count as an opened step. The whole example is stored with type, version, results and times. `oracle_of()` decides the kind. The first question uses another wording than the example (FR-LOOP-8). The example can be
  reopened from the questions. TEACH to TRANSFER is temporary until BUILD exists (M4).
- **No kernel:** summary and key ideas stay the teach step; FR-LOOP-3 is **not met** there. **No WorkedSteps component:** the catalog's Timeline with PredictionCheck and MathBlock children, reusable for hobby examples.
- **Built, kernels (2027-01-02):** `walks.py` (12 families) and `code_walks.py`, ops `walk` and `check_step`. Spike for (2): 16 of 20 hand-written classic programs at first, below the 90% bar. Causes: `d += 1` taken for a plain
  assignment, several variables changing at once, recursion using up the unseen inputs. Fixed; when no given input works, a nearby one is used (a whole number in between, a shorter list or text). Now 19 of 20; measured on
  hand-written programs, not on model-written ones.

### D-130, as built and after two reviews (2027-01-02)

- Storage is a `lessons` table (migration 0009). The surface id changes with each answer so the browser draws the new state.
- 19 of 20 test programs give a good example; programs the model writes may do worse. Concepts without a kernel get no example.
- Review of the screen and loop: 8 findings. Fixed: an answer carries the step it is for (`component_id`), so an old page or a double press no longer uses up the next prediction; "Another example" is offered only when the kernel
  can make one, and says so if none is left; a second example shows no open question and repeats no numbers; functions are left out of recorded variables; answers are shown as the program writes them; "Show me" is not announced as "Not
  quite"; the focus goes to what replaced a pressed button.
- **Left as it is:** readiness counts any typed prediction as worked on, so one right and one wrong gives 0.75. It only chooses which button stands out; predictions give no marks. Revisit with the hobby lessons.
- The frame will carry the hobby lessons of D-131 (on `m3-plan`): `Lesson.kind` and the migration must then allow lessons without a kernel.
