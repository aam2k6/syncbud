# Lessons

Read this at the start of every milestone (PROMPT.md 1.7, rule 5). Each entry: what happened,
the root cause, and the rule that prevents it. Newest milestone first.

## M1

### Local-model quality was measured late
- **What:** the 3–4B model's quality against the 0.90 recall target was first measured after
  the compiler was built, and fell short (best 0.72, ADR-002).
- **Root cause:** no early spike tested the riskiest assumption ("a 3–4B local model can reach
  0.90 recall") on a small sample.
- **Rule:** pre-mortem plus fast spikes at milestone start; run the quality gates on 2–3 cases
  in the first days (rules 2 and 4).

### Ollama grammars: regex patterns crash, string lengths crawl
- **What:** HTTP 500 on schemas with `pattern`; with `minLength`/`maxLength` sampling dropped to
  1.4 tok/s (19–20 tok/s without), and calls hit the 600 s timeout.
- **Root cause:** llama.cpp turns JSON Schema into a GBNF grammar; regexes are unsupported, and
  `{1,280}` length bounds expand into hundreds of grammar states.
- **Rule:** never send `pattern` or string lengths to a local grammar; validate the full
  schema after the reply (D-017). Time one structured call per new schema in a spike.

### Grammar keys come out in alphabetical order
- **What:** AimTypeMix wrote `habit` first, so half the skill aims read as habits; RubricItems
  wrote `choices` and `correct` before `prompt` (the answer before the question).
- **Root cause:** the grammar conversion orders object keys alphabetically, not as declared.
- **Rule:** local first attempts use JSON mode with the schema in the prompt; the grammar only
  on the repair retry (D-019). Look at the raw output of a constrained call, not only at
  whether it validates.

### Repair turns ran out of context
- **What:** repairs were cut off at 256 output tokens, so long replies never got repaired.
- **Root cause:** the repair turn resent the whole first reply plus the schema inside the fixed
  4096-token context.
- **Rule:** budget prompt + output against `num_ctx` for every call, including retries; a long
  local reply is repaired by a fresh call naming the errors, without echoing the reply.

### The model copied the schema's own description into its reply
- **What:** JSON-mode replies carried an extra `description` field and failed validation.
- **Root cause:** the schema shown in the prompt kept its root `description`, which the model
  treated as a field to fill.
- **Rule:** show the model only the structural schema (no root title or description).

### Output budget larger than the context
- **What:** skeleton calls asked for 4096 output tokens with a 4096 context; the model shifted
  context and looped into repetition.
- **Root cause:** `max_tokens` was not clamped to what is left after the prompt.
- **Rule:** clamp local `max_tokens` to `num_ctx - prompt` and send `num_ctx` explicitly.

### Ollama OOM-killed at the 3 GB limit
- **What:** the runner was killed mid-call ("signal: killed").
- **Root cause:** the default f16 KV cache plus a larger default context exceeded 3 GB.
- **Rule:** fixed 4096 context, flash attention, `q8_0` KV cache; check `memory.events` for
  `oom_kill` whenever a local call returns 500.

### Wikipedia searched the learner's intent words
- **What:** "Understand Bayes' theorem" found only "Bayesian network".
- **Root cause:** the whole aim, including "understand", "how … works", was the search query.
- **Rule:** search for the topic (strip intent words) and test retrieval on several real aims.

### Small models write code on one line or in fences
- **What:** the code differential failed with SyntaxError on literal `\n` and on Markdown fences.
- **Root cause:** double-escaped newlines and fences in the model's JSON string.
- **Rule:** deterministic clean-up before the sandbox judges code; the differential still
  decides correctness.

### Prompt examples leaked into the golden sets
- **What:** "Understand Bayes' theorem", "Write SQL joins", "Horror films" are both prompt
  examples and golden rows, which flatters the gate scores.
- **Root cause:** prompts and golden sets were written from the same mental list.
- **Rule:** prompt examples must not appear in any golden set; check with a grep.

### A prompt named an example with no valid answer
- **What:** the safety prompt listed "horror films" as neutral_skin, but no allowed category fitted;
  the model invented "horror".
- **Root cause:** the instruction and the enum were written separately.
- **Rule:** every example in a prompt must have a valid output under the schema.

### Free hosted tiers are rate-limited per minute
- **What:** Groq's free tier allows 10 requests/minute; with the 80% cutoff, a compile fell back to
  the local model after 8 calls and every compile became "mixed".
- **Root cause:** the router treated a minute-window cutoff like a hard failure.
- **Rule:** background work waits for the minute window or a short 429 (`quota_wait_s`); only
  the learning loop falls back at once (NFR-REL-1).

### The same intent-word problem appeared twice
- **What:** after fixing the Wikipedia query, the cache key still kept "learn", "explain",
  "how … works": only 9/18 learner phrasings hit a seed at the fixed 0.92 threshold.
- **Root cause:** the fix was applied to one use of the topic (search), not to every place a
  topic is matched (cache key).
- **Rule:** when fixing a text-normalisation bug, find every place the same text is matched
  and fix them together; one shared function (`search_query`) feeds both.

### A test slept for real
- **What:** a worker test took 50 s: the router waited for a real minute window.
- **Root cause:** time-based behaviour used the real clock and `asyncio.sleep`.
- **Rule:** time-based code takes an injectable clock and sleep; tests use a fake one.

### Eval tooling
- structlog writes to stdout: read the harness's `--out` file, never parse its stdout.
- Cassette keys include the exact prompt: any prompt change needs a re-record, and replay
  fails loudly on a miss. Delete stale cassettes after prompt changes.
- `fakeredis`: share one `FakeServer` between async and sync clients.

### Wikipedia throttled a burst of requests (2026-12-21)
- **What:** a spike fetching pages for 15 aims got HTTP 429, then even single requests were
  refused for a while; the eval recorder shares the same IP.
- **Root cause:** a burst of large extract requests with a generic User-Agent and no Retry-After
  handling. Wikimedia asks for a User-Agent with contact details.
- **Rule:** one request at a time with pauses in spikes; reuse recorded cassettes when they hold
  the data; the client retries once after 429/503 honouring Retry-After (capped 30 s). Never
  run a live-Wikipedia spike while a recording is running.

### Ollama OOM-killed again: llama-server's prompt cache (2026-12-21)
- **What:** the 3.7-hour recording failed the big-o aim in 1.0 s with HTTP 500. The runner had
  been killed (`OOMKilled=true`, 3 times in the run); the first call after the kill failed the
  whole compile. Two earlier kills were hidden because a parallel draft survived.
- **Root cause:** llama-server (inside Ollama 0.40) keeps a RAM prompt cache, default 8 GiB
  (`--cache-ram`). It grew by ~180 MiB per distinct prompt (26 prompts, 2.1 GiB seen) on top of
  the 2.7 GiB model in a 3 GB container. The earlier OOM rule fixed the KV cache only, and was
  checked with single calls, not a long run. Separately, the router gave local calls no retry
  on a server error, so one transient 500 killed a compile.
- **Rule:** `LLAMA_ARG_CACHE_RAM=0` in compose and k8s (D-024). Check a model server's memory
  over a long run (many distinct prompts), not one call; read the server's own cache limits
  in its startup log. Local calls retry once after 5xx/connection loss; any `llm.error` in an
  eval log is investigated, even when the aim still passes.

### Wikipedia errors hidden in HTTP 200 replies (2026-12-21)
- **What:** 3 golden aims compiled with no sources. photosynthesis and linear-regression got
  HTTP 200 with `{"error": {"code": "cirrussearch-too-busy-error"}}`, read as "no results"
  with no log line; big-o got a connect timeout, then the compile continued ungrounded. The
  eval still scored them, and the recorder saved the error bodies.
- **Root cause:** the client checked only HTTP status; MediaWiki reports API errors in the
  JSON body with HTTP 200 (API:Errors_and_warnings). The client did not retry network
  errors, and the harness did not check that a compile had sources.
- **Rule:** check the API's own error format, not only the status code. Busy codes and network
  errors get one retry; other API errors raise, so grounding logs `wikipedia_failed`. HTTP
  cassettes record only usable replies (`keep=wikipedia.recordable`). The eval counts a golden
  aim with no sources as an error.

### `.env` parsed three different ways (2026-12-21)
- **What:** `make eval-hosted` sourced `.env` with the shell; an unquoted User-Agent with
  parentheses stopped the shell at that line ("syntax error near unexpected token `('"), so
  the variable was silently missing. Testing `uv run --env-file` instead printed part of the
  private value in uv's parse warning.
- **Root cause:** compose, the shell and uv each parse `.env` differently; only compose accepts
  an unquoted value with spaces. Parser warnings can echo the offending value.
- **Rule:** tools read `.env` with python-dotenv (same rules as compose), never `. ./.env`;
  `.env.example` shows quoted values. Never test a parser on a secrets file in a way that can
  echo values: report only set/unset and lengths, and filter stderr.

### The recall matcher counted sibling concepts as matches (2026-12-22)
- **What:** golden-aim recall used cosine ≥ 0.82 (bge-small) or 50% word overlap. On 88
  labelled pairs, siblings scored above the cut ("posterior probability" / "Prior Probability"
  0.914, "demand curve" / "Supply Curve" 0.832, "quadratic time" / "Quadratic Formula" 0.821)
  and "linear time" overlapped "Time Complexity"; true synonyms scored far below it ("R²" /
  "coefficient of determination" 0.654). Recall numbers were partly noise in both directions.
- **Root cause:** the threshold was picked by eye, never calibrated on true and false pairs;
  small embedding models put any two terms from one field close together.
- **Rule:** a metric's matcher gets a labelled true/false pair set before its numbers are used,
  and a CI gate on it. Embeddings only auto-accept near-copies (≥ 0.95); the uncertain band
  goes to a strong judge whose decisions are logged and replayed (D-026).
- **Also:** the first judge runs fell back to weaker models when Groq rate-limited (tokens
  per minute), and a stopped run still saved those answers to the cassette in its `finally`
  block, so a later run replayed them. The judge now has no fallback, refuses any answer not
  from the strongest model (cassette hits included), and the cassette holds only
  gpt-oss-120b entries. Check which provider produced every logged answer before reading
  the numbers.
- **Also:** the judge first spent one request per aim and report (66 a run) though the config
  already said gpt-oss-120b has 100 requests a day; Groq's 429 confirmed it ("RPD: Limit
  100"). Size any hosted workload against the provider's daily budget before running it:
  cache per question and batch, so a full re-score costs about 10 requests.

### Title similarity picked a page on a surface word (2026-12-22)
- **What:** D-025 chose the Wikipedia page by embedding similarity of title and query.
  "vaccines train the immune system" picked "Trained immunity" (0.872) over "Vaccine" (0.791).
- **Root cause:** embedding similarity of short strings follows shared words ("train" /
  "Trained"), not topic; the D-025 spike checked only the aims whose top hit was wrong then.
- **Rule:** when a search hit's title is itself a phrase of the query, it is the main-topic
  page (D-027). After changing a selection rule, print the choice for every golden aim, not
  only the ones that motivated the change.

### Consensus let a 5-concept map through (2026-12-22)
- **What:** binary-search recall fell to 0.17: three ungrounded drafts named the same ideas
  differently, consensus kept 5 of 22 clusters (exactly the absolute minimum), so the
  fallback never fired and the map had 6 low-level concepts.
- **Root cause:** an absolute floor (5) with no relation to draft size; ungrounded drafts vary
  more in wording than grounded ones did.
- **Rule:** quality floors are relative to the input as well as absolute: fall back to the
  most-agreeing draft when consensus keeps < 60% of the median draft (D-028). Look at any aim
  whose score drops sharply after a change before reading the mean.

### A batch larger than the minute's token limit can never succeed (2026-12-22)
- **What:** the batched re-score (25 questions, `max_tokens=8192`) retried for 45 minutes and
  failed: every request asked for more than gpt-oss-120b's free 8,000 tokens per minute.
- **Root cause:** I sized the batch only against requests per day; Groq counts the prompt
  plus `max_tokens` against the per-minute token limit, and I had not read the
  `x-ratelimit-limit-tokens` header.
- **Rule:** before any hosted workload, read every limit the provider reports (requests and
  tokens, per minute and per day) and size each request so prompt + `max_tokens` fits the
  smallest one; save results after every request so a late failure keeps the work done.

### A background job waited hours on a dead worker (2026-12-22)
- **What:** the e2e recording sat for 1.5 hours: the compile worker had exited after one
  Redis connect timeout and nothing restarted it.
- **Root cause:** library defaults (arq: 1 s connect timeout, no retry) and no Compose restart
  policy; I checked the recording only by its log file, which showed no error.
- **Rule:** long background runs get a liveness check of every container they depend on
  (`docker compose ps`), not only their own log; services get a restart policy and timeouts
  that survive a busy host (D-029).

### The API sent JSON its own client rejects (2026-12-22)
- **What:** the first e2e run on the real stack showed "This aim could not be loaded" for every
  map: FastAPI serialized optional A2UI fields as `"@accessibility": null`, and the web zod
  gate (generated from the same JSON Schemas) rejects null where an object or nothing is
  allowed. `/concepts/*` and `/actions` had the same fault.
- **Root cause:** API tests read fields from the response but never checked it against the
  schema the client enforces; the e2e suite, which would have caught it, ran on the stack
  only at the end of the milestone.
- **Rule:** every API test that reads a response body checks it against its JSON Schema
  (`wire_errors` in `services/api/tests/test_aims.py`); run the e2e suite on the stack as soon
  as a user flow exists, not at the milestone's end.

### Refused requests counted as used (2026-12-22)
- **What:** the re-score stalled for 45 minutes: the router had stopped trying Groq at all.
- **Root cause:** the 80% budget counter incremented before each request, so 429 replies
  counted; long rate-limit waits fill the counter with requests that were never served.
- **Rule:** a usage counter counts what the provider served, not what was attempted (D-030).
  When a background run waits, check which provider its recent attempts reached, not only
  that it is still alive.

## Check the content, not only the status (M1, ADR-007)
- **What happened:** six CPU compiles finished "ready" with every concept and every quiz in
  place, and I first reported only "3 concepts without quiz questions" (those were math
  concepts, which is correct). A database check then showed 72% of concepts had silently used
  the details fallback: each timed-out 6-concept batch was retried unchanged and timed out again.
- **Root cause:** a fallback with no signal, and a retry that repeats the failing request.
- **Rule:** every fallback logs a warning with counts and is checked in timing or eval reports;
  a retry after a timeout must make the request smaller or cheaper, never repeat it as is.

## Integration tests must pass on a fresh database (M1, CI)
- **What happened:** the cache round-trip test passed on my machine and failed in CI. It looked
  up the raw aim text, while the compiler stores the canonical key's embedding (0.86 < 0.92
  with the test embedder). Locally, rows left by earlier runs answered the lookup.
- **Root cause:** a shared, long-lived dev database hid a wrong test.
- **Rule:** before pushing, run `make test-integration` against a fresh, migrated database (or
  rely on CI's fresh stack), and never let a test's assertion be satisfiable by older rows.

## pnpm silently exempted a too-new package from the release-age policy (M2, 2026-12-23)
- What happened: `pnpm add -E lucide-react@1.96.0` (released that morning) added a
  `minimumReleaseAgeExclude` entry to pnpm-workspace.yaml instead of refusing, and it was
  committed (8ade77a). The supply-chain policy was bypassed without anyone deciding to.
- Root cause: I took the newest version from `pnpm view` and did not read the full diff of
  workspace files after `pnpm add`.
- Rule: pick a dependency version at least 7 days old (`pnpm view <pkg> time`), and check
  `git diff pnpm-workspace.yaml` after every `pnpm add`; an exclusion there is never accepted
  silently.

## Never format generated code (2026-12-23)
- What happened: after codegen I ran `ruff format services packages/schemas/gen-py`; ruff
  reformatted all 48 generated models and the commit was pushed. CI's codegen-fresh job would
  have failed (fresh codegen differs from the committed files).
- Root cause: I added the generated folder to a format command by habit; ruff's config does
  not exclude it from an explicit path.
- Rule: run codegen, then format only hand-written paths (`services`, `evals`, `apps`); after
  codegen, `git diff --stat` must show only the schemas you changed.

## uv --env-file echoes part of a value it cannot parse (2026-12-23, M2)
- **What happened:** `uv run --env-file .env` failed on an unquoted value with spaces and
  printed the value's start in its warning, so part of SYNCBUD_HTTP_USER_AGENT reached the
  terminal; the variable was also not set for the run.
- **Root cause:** uv's dotenv parser is stricter than python-dotenv, and its warning quotes
  the input.
- **Rule:** never pass `.env` to `uv --env-file`. Load the keys a script needs with
  python-dotenv in a wrapper that prints nothing (or the harness's own `--env-file`).

## Wikidata labels may be under `mul`, not `en` (2026-12-23, M2)
- **What happened:** 13 of 384 seed titles "had no item"; their items existed but had only a
  multilingual (`mul`) label, so the `en`-only label lookup dropped them, in linking as well.
- **Root cause:** Wikidata moved many proper-name labels to `mul`; the code assumed `en`.
- **Rule:** request `languages=en|mul` and fall back to `mul`. When a lookup "finds nothing"
  for a well-known item, dump the raw response before blaming the input.

## A new file overwrote an existing test module of the same name (2026-12-23, M2)
- **What happened:** writing `tests_core/test_seeds.py` for hobby seeds replaced the aim-seed
  tests (ADR-009) with the same name; the gate still passed because the new tests passed.
  Caught at staging (`M`, not `A`).
- **Root cause:** writing with a heredoc does not warn about an existing file.
- **Rule:** before creating a file with a shell heredoc, check it does not exist (`ls` or
  `test -e`); read `git status` before committing: a new file must show `A`.


## A lookup table keyed by untrusted text found Object.prototype (2026-12-24)
- **What happened:** the A2UI gate looked component names up in a plain object; "constructor"
  returned a function and the gate threw. A fuzz test caught it only now and then, so since M1 the
  suite looked flaky instead of failing.
- **Root cause:** `obj[name]` on a `{}` literal also reads inherited members.
- **Rule:** look up untrusted keys with `Object.hasOwn` (or use a `Map`). Treat an intermittent
  failure from a property test as a bug to reproduce with its seed, never as noise.

## Committed with a failing gate, twice in one session (2026-12-24)
- **What happened:** 2ef42e6 went in with a mypy error and a TS error in a new test file: the
  gate ran before the last edits. Later a `prettier --write` on three files reformatted the
  whole web tree (the repo has no Prettier config); it was reverted and the edits re-applied.
- **Rule:** the gate (`make lint typecheck`, web `pnpm typecheck lint`, tests) runs after the
  last edit, right before `git commit`, and its exit code is read. It happened a third time (9ae81e3) because
  pytest sat between `;` in a chain: write `gate && tests && commit`, never `;` before commit. Never run a formatter
  the repo doesn't configure; never point one at a directory.

## Optional API fields: absent, never null (2026-12-24)
- **What happened:** pydantic serialised an unset optional array as `null`; the web zod schema
  accepts the array or no key, so every onboarding card failed to load. Web unit tests mock the
  API, so only e2e caught it.
- **Rule:** routes whose schemas have optional fields use `response_model_exclude_unset=True`,
  and an API test asserts no optional field is `null`.

## Local e2e reruns hit the daily aim limit (2026-12-24)
- **What happened:** after many local e2e runs, Start failed: 20 new aims per day per IP
  (NFR-SEC-4) were used up. CI starts a fresh stack, so it never sees this.
- **Rule:** if Start stops navigating in local e2e, check for a 429 first. Clear only the
  `rl:*` keys in the e2e Redis; never raise the limit.

## Wikipedia section headings are not a reliable "work" signal for people (2026-12-24)
- **What happened:** the first people rule read only sections with headings like "Career" or
  "Discography". The spike showed most career chapters are titled by years ("2014-2018: 1989
  and Reputation"), and some mix in personal life ("2008-2010: I Am... Sasha Fierce and
  marriage").
- **Rule:** filter people's text paragraph by paragraph, not only by heading; check heading
  rules on real articles (spike) before relying on them.

## A "rules since" date was set in the future (2026-12-24)
- **What happened:** D-069's `RULES_SINCE` was 12:00 UTC on the day it landed at 10:15, so
  schemas built under the new rules that morning still counted as old. The extra Wikidata
  lookup per seed also made pre-warm hit rate limits (22 of 383 seeds failed; each passed
  alone).
- **Rule:** a cut-over timestamp is the commit time, never a guess ahead. Skip network
  lookups whose answer cannot change the result.

## The worktree stack had no User-Agent, and the worker could not write a new cassette (2026-12-24)
- **What happened:** the m2 worktree's `.env` has no `SYNCBUD_HTTP_USER_AGENT`, so its
  workers called Wikimedia with the generic default agent and were rate-limited (429). A
  cassette file created on the host was not writable by the container's user, so every
  resolve failed while recording.
- **Rule:** before a stack calls Wikimedia, check inside the container that the User-Agent is
  set (print "set" or "empty", never the value). Inject it from the main `.env` into the
  command's environment. Before recording, make the cassette files writable; restore them
  after.

## A null optional field again (2026-12-24)
- **What happened:** `UserHobby.description` went out as `null`. It is the same bug as
  `follow_ups: null` this morning, and the web refused every new hobby. The page tests fake
  the API, so only e2e caught it.
- **Rule:** the API test for any new optional field asserts the key is absent when unset.

## 2026-12-24 Linking round (D-079..D-081)
- **A prompt example came from a held-out set.** I wrote "minecraft redstone" into
  hobby_link v3 as an example; the eval guard test caught it before any run. Root cause:
  writing examples from memory of the misses. Rule: prompt examples are generic wording, and
  the guard test runs before every eval.
- **A new prompt rule broke an old case type.** v3's "pass it over when ... a person who plays"
  made the model refuse authors and artists (4 regressions). Root cause: a rule written for
  one miss type without checking which correct cases it touches. Rule: diff every scored run
  against the previous one per case ("REGRESSED" list), not only the total.
- **Set overlap is easy to miss.** 27 of the first set-6 drafts repeated an earlier phrase or
  answer item. Rule: check text and answer item against every earlier set (dev included)
  before freezing.
- **A set is unseen only once.** After fixing on set 6's misses, set 6 is seen; a fresh set 7
  was frozen before the next run. Rule: report the first score of each set as its unseen
  number; never re-score a seen set as unseen.
- **"Quiet" is not "drained".** A log-count check said the e2e workers were idle while 23
  jobs were queued. Rule: read the worker's own `recording health` line (queued, ongoing).
- **My local gate was narrower than CI.** I ran service tests only; CI's whole-repo pytest
  and `pnpm -r test` include the schema round-trip tests, which fail for 11 M2 schemas
  without examples. It surfaced only once the draft PR started CI. Rule: the local gate is
  CI's own commands (`make lint typecheck`, `uv run pytest`, `pnpm -r test`); a schema
  gets a valid example in the same commit that adds it.
- **`RULES_SINCE` in the future, a second time.** I set it to "a few minutes from now";
  two tests failed because fresh schemas looked outdated (the gate caught it before commit).
  Root cause: picking a round future time. Rule: a past time, and a test now asserts it is
  never in the future.
- **Thin schemas were mostly citation misses, not thin articles** (D-083). Rule: when a
  quality number has a tail, spike the tail's raw model output before tuning anything.

## Timing runs use up the e2e aim limit (2026-12-23)
- What happened: after 22 timed aims from localhost, 4 e2e tests failed with timeouts. The
  API's per-IP limit (20 new aims a day, NFR-SEC-4) was returning 429 to the browser.
- Root cause: timing scripts and e2e share one IP and one Redis on the dev stack.
- Rule: before e2e after any timing run, clear the local counters
  (`redis-cli --scan --pattern 'rl:aims:*ip:*' | xargs redis-cli del`, dev stack only), and
  read a 429 in the API log before debugging a UI timeout.

## Read the gate before committing (2026-12-23)
- What happened: I ran `make lint typecheck test` in the background, then committed and pushed
  242aa8d before reading its result. It had failed: the A2UI fuzz test found that a component
  named `__proto__` made the validator throw (a plain-object lookup reached Object.prototype).
- Root cause: commit was chained after a background job instead of after its result; and the
  validator used `COMPONENT_SCHEMAS[name]` on untrusted names.
- Rule: commit only after reading `exit=0` from the gate. Look up untrusted names in objects
  with `Object.hasOwn` (or a `Map`), never by plain indexing.

## Test the stop path end to end (2026-12-23)
- What happened: the first hosted run stopped on quota as designed, then crashed in the
  summary (`KeyError: 'seconds'` on the not-run rows) and wrote no report. The replay meant to
  rebuild the report then failed 5 of 7 aims, because cassette misses were counted as quota.
- Root cause: the stop path and replay path were each tested in parts, never as one run.
- Rule: for any early-stop path, test the summary on a run that stopped (not_run rows), and
  check that a replay leaves every shared counter unchanged.

## No git stash while a job writes tracked files (2026-12-23)
- What happened: to gate one commit without another change, I ran `git stash --keep-index`
  while the local re-record was writing its cassette (a tracked file). The stash captured a
  snapshot of the cassette, and `stash pop` then refused to run because the job had written
  more since; no data was lost only because the pop aborted.
- Root cause: stash saves and restores every changed tracked file, including files another
  process is writing.
- Rule: while a job writes tracked files, never stash or check out; split commits with
  `git add <paths>` and gate in a separate worktree, or wait for the job.

## The hosted budget counted requests, but the free tiers cap tokens (2026-12-24)
- What happened: the judge.v4 rescore (42 Groq requests, each batch sized to fill the 8K
  tokens-per-minute window) spent Groq's 200K tokens per day for gpt-oss-120b while the request
  counter showed 42 of 100. Hosted run 2 then got 429s from Groq on every call and from
  Cloudflare after 57 calls (10K neurons a day at about 175 per call, not the 70-91 estimated
  from one call). 5 of 7 aims failed; the run is not a measurement.
- Root cause: D-039 modelled each provider's limit as requests per day only; Groq's TPD and
  Cloudflare's neurons were known from their docs but not checked when the judge was batched
  for size. The router also retried a daily-limit 429 every 20 s as if it were a minute limit.
- Rule: a quota budget covers every limit the provider publishes (requests, tokens, neurons),
  per day and per minute, and is checked against the provider's docs before a run; a daily
  limit error stops the provider for the day. Plan the day's hosted work (judge included)
  against the token budget, not the request count.

## 2026-12-25 Run 2 review (M1.5)
- **What:** my first fixes for the quadratics bug and the failure-mode merge both had real
  flaws (an OR of two judge calls; a cosine-only merge that joined "lower" and "upper bound";
  a merge that changed recorded prompts), and my draft report lines quoted precision.v2's 97.3%
  without saying it failed its gate and compared run 1 and run 2 although 4 of 6 maps were the
  same replayed maps. Independent reviewers found all of it.
- **Root cause:** grading my own work: I checked that tests passed and numbers moved the right
  way, not what could make them wrong.
- **Rule:** a fresh reviewer at every checkpoint (CLAUDE.md, Review & guidance rules B), before
  any number is reported; a paired comparison first checks which items actually changed.
- **What:** the scratchpad (/tmp) was wiped by a WSL restart: the secret-guard script and the
  M2 worktree were gone. The guard also always ran against ~/dev/syncbud, so worktree commits
  were checked against the wrong tree.
- **Rule:** tools I rely on across days live outside /tmp
  (~/.local/share/syncbud-night/secret-guard.sh) and check the repo they are run from; git
  worktrees are created outside /tmp.

## 2026-12-26 Recall went up while lesson order got worse (M1.5)
- **What:** the recovery step raised recall, but linked basics after the ideas that need them, then
  carried a sibling's link over. Recall and precision see neither. I also reported failure modes
  as restored when the test only covered an empty list.
- **Root cause:** I checked the number being improved, not the rest of the map; cosine 0.85 was
  treated as "the same idea" though siblings reach 0.92.
- **Rule:** a step that adds concepts is checked on links and failure modes from real replays, not
  only on recall; a test starts from a realistic (full) map; identity needs wording, not cosine
  alone.
- **What:** a re-run stopped by quota overwrote a complete report under the same name.
- **Rule:** a re-run writes a new file name; a shorter run never replaces a longer one.

## 2026-12-26 The stopwatch was wrong and a timed-out map looked busy for ever (M1.5)
- **What:** the CPU timer read 8% high on WSL2; a job stopped by its timeout left the aim "compiling".
- **Root cause:** CLOCK_MONOTONIC was trusted without a check; `except Exception` does not catch
  CancelledError.
- **Rule:** compare a timer with timestamps from the logs before reporting it; test each job's timeout
  path for a final status.

## 2026-12-30 Three days of work rested on a check nobody had done (M1.5)
- **What:** the recovery step was built, timed and scored for days; then a blind look at the 45 ideas it adds failed it in half a minute.
- **Root cause:** recall was measured from the start, precision only by a judge known to be unproven (D-088).
- **Rule:** a step that adds ideas gets a blind look at the added ideas, with planted bad ones, on its first small sample, before more is built on it.

## A test with a 10 ms budget passed here and failed on GitHub (2027-01-01)

- **What:** the hobby-search cap test gave the search 0.01 s; on GitHub's slower machine the time was up before the look-ups had started, and the Python check failed.
- **Root cause:** the test measured the machine's speed, not the rule. Three repeats on a fast, idle laptop proved nothing about a slow one.
- **Rule:** tests wait for events (a gate the test opens), never for short times; before a push, run new async tests once on a busy processor.
