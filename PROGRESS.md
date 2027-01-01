# SyncBud progress

Updated after every working step, so work can resume from here.

## M1.5 now (2026-12-30): the recovery step is off
- **Recall as it will ship: hosted 0.546, local 0.755; target 0.90, not met.** The step reached 0.653 and 0.790 but added too many repeats and
  doubtful ideas (4 clear, 8 unsure of 45): precision 0.864, limit 0.888
  (ADR-011 C, D-113; an AI reviewer's marks, all 12 planted bad ideas caught). Figures below that include the step are history.
- **Limits of the 0.546:** the 15 tuning aims, compiled on older code (f0a41b9), and the judge contradicts itself: 0.490 without five disputed credits, 0.479 with every
  twice-answered link refused. The judge also fails its own pair check (110 of 113, 3 false matches, D-114), so every score here can be too high:
  about 0.491 hosted and 0.728 local by a reviewer's reading. **Until the judge is repaired these scores decide nothing (ADR-012).** The repair comes right after the PR.
- **"M1.5 part 1" PR (2027-01-01):** all three browser maps recorded again without the step; browser tests 12 of 12 with the new typed-answer test (D-103), database, sandbox and golden
  sets pass; matcher pair check by ADR-012. Merged on 1 Jan 2027 (PR #5). Now: the judge repair (D-115).
- **Route to 0.90:** v3 key terms (D-096), with a repeat filter, and the same blind check of its added ideas before anything ships.

## M2 now (1 Jan 2027): brought up to date with main, screens reviewed
- M1.5 part 1 is merged (PR #5, `7f7d7af`; all 15 checks on main green). M2 has it, and adds migration 0007 after M1.5's 0006.
- Look review, delegated by Akul to fresh reviewer agents (AI checks, D-116): approved after fixes. Main finds: the picker's search never asked the server (FR-HOB-3), two
  hobbies sharing a name blocked each other, and two screens promised hobby-matched lessons before M3. All fixed.
- **Left for M2:** the 5-person usability test (Akul; `docs/usability/M2-test-script.md`), then Akul merges PR #4. Real sign-in apps wait for the deploy.
- **M1.5 part 2** goes on next to it, on its own branch (`m1.5-judge`): the judge repair (D-115).

## M2 history, 23-24 December 2026
- Active: `m2-hobbies` again since 00:35 UTC 2026-12-24 (earlier 21:10-00:00 UTC 2026-12-23):
  M1.5 spent today's hosted quota by 00:28 UTC (D-061 on m1.5) and resumes 00:30 UTC
  2026-12-25. Own Compose project `syncbud-m2`; the worker image is tagged `:m2` via a local
  override so M1.5's `:dev` image is untouched.
- Design review (Akul, 2026-12-24): direction approved; nine fixes done (D-063), screenshots
  re-shot into docs/design/review/ (now with 6-aim-waiting). Akul approved the waiting page;
  versus and preview still under his review: no other new M2 UI until he confirms.
- Akul's answers (D-064), in order: friendly seed names (done); seed and linking review page
  (docs/review/M2-seeds-and-linking.md) and usability script (docs/usability/M2-test-script.md)
  (done); guest-to-account merge with mocked OAuth (done on the API, D-065; sign-in button
  held with the other new UI); waiting-page polish (done, D-066; also fixed an A2UI gate bug
  found by fuzzing). All gates green; e2e 10 passed; screenshots re-shot (1006e49).
- Akul's decisions (2026-12-24, D-067/D-068): seeds (follow-up chips, Pokémon once, 3 replaced),
  design review 2 fixes and Sign in: done, e2e 14 passed. Design review closed.
- D-069 done: thin articles borrow the parent's; people by their work only (red-team test,
  live check on 3 people). D-070: token clock-skew leeway (intermittent 401s in tests).
- Linking (D-075..D-081): pooled over held-out 1-7 = 0.931 (229/246), 95% CI 0.892-0.956; unseen set 7 = 0.937, CI 0.848-0.975. Akul's goal met. Seed list approved (D-078).
- Next on M2: pre-warm the new seeds, web wired to the real profile API (chips send QIDs).
- M1.5 hosted run 2 resumes at 00:00 UTC 2026-12-25.
- Switch back to `m1.5-recall` at 00:30 UTC 2026-12-25 (after the pre-warm): the pairs-gate
  judge fix, then hosted run 2 within the D-061 token budget. Never two Docker stacks at once.

## M2 Interest Profiler, onboarding and hobby drawer (branch `m2-hobbies`)
- Pre-warm after the seed review (17:26-17:49 UTC): 379/379, 0 failures; Ready-on-pick 97.4% (369/379; target 95%). Demo doc docs/demos/M2.md drafted.
- D-083 (quotes cited under the wrong number or nearly verbatim still count as evidence): Ready-on-pick 97.4% -> 99.2% (376/379).
- D-084 (Akul): every citation stores the exact source text cut from the passage (`Citation.quote`), never the model's quote; a near-match whose differing words hold a negation or number is rejected. Pre-warm rebuilds unquoted schemas within its budget (next pre-warm run).
- D-085 (Akul): hobby choice mode (best fit by default, favourites first as a setting, reason label) written into SRS 4.4.3 / FR-SEL-12 to 14 (+ change log, section 16), PROMPT 5.11 and M6, and docs/plans/M6.md. Built in M6, not now.
- M2 gate, local parts (evening 2026-12-24): all met (docs/plans/M2.md). Injection 3/3 on the final code, integration 9/9, screens re-shot. Left for Akul: usability test, screenshot approval, OAuth apps.
- Draft PR #4 (Akul, 2026-12-24): CI runs on every push; all checks green at 60f0b2f. Akul merges after the M2 gate.
- Second-reader verdicts recorded (D-082): pooled top-1 unchanged (0.931), strict 0.907 -> 0.919. The witcher item accepted by Akul.
Plan: [docs/plans/M2.md](docs/plans/M2.md). Local model and cassettes only.

### Running jobs

### Open: linking below target (FR-INT-1, rule 1)
- Honest held-out top-1 0.792 twice (held-out 1 after D-054, held-out 2 after D-055);
  target 0.85. Diagnostic: 3 of 8 misses are retrieval (descriptive suffixes such as
  "films", "novels"), 4 are same-named items (golden review for Akul), 1 a real pick error.
  D-056 (suffix-free search) on fresh held-out 3: 0.75. D-057 (restate) 0.667 and twice the
  latency: reverted. Answer-key convention (exact narrower item vs broader article) needs
  Akul's decision before the next attempt; then (c) hosted pick after M1.5, or (b).

### Done
- First pre-warm (2026-12-24 00:36-06:06 UTC, local qwen3-4b on CPU, 5.5 h): 381/381 seeds
  cached, 372 ready (>= 3 elements), 9 thin_sources, 0 errors. Seed Ready-on-pick: 97.6%
  (target >= 95%), measured on the cache by QID; the API pick check comes with the web e2e.
- Plan with pre-mortem (spikes A-E). LESSONS.md read.
- Spike E passed: every token pair and all 360 skin hues reach WCAG AA in both themes.
- Design system (D-040): DESIGN.md, semantic tokens, Bricolage Grotesque + Atkinson
  Hyperlegible Next, Lucide icons; onboarding, Home, drawer, aim and concept pages restyled
  and checked from screenshots (desktop/mobile, light/dark; `e2e/screens.spec.ts`). e2e 10/10
  with axe. M2 runs its own Compose project (`COMPOSE_PROJECT_NAME=syncbud-m2`): the
  `syncbud` volume holds M1.5's migration 0006, which main does not have.
- Spikes A-D (docs/plans/M2.md). Screenshots for Akul's review: docs/design/review/.
- Backend (2026-12-23 evening):
  - D-043 Bradley-Terry weights (FR-INT-8): MM fit with a weak prior, reorder as adjacent
    swaps; synthetic choices recover the true order.
  - D-044 linking (FR-INT-1): hinted Wikipedia + Wikidata candidates, the local model picks;
    live 7/8 on spike A's strings (miss: Dune -> franchise).
  - D-045 tree (FR-INT-2): depth >= 2 for 15/15 of spike B's hobbies (13/15 before fixes).
  - D-046 cited extraction (FR-INT-3, FR-INT-6): lean pass 15/15 cited elements on Knitting,
    Badminton, Chess, 47-56 s each on CPU; instruction-like passages never sent.
  - D-047 migration 0007 (hobby tables) + profile store/service (FR-INT-5, FR-INT-8): cap 10,
    soft delete + purge, profile hash; same scenario on memory and Postgres.
  - FR-INT-4 global cache (nodes by QID+depth, versioned schemas, stale after 30 days).
  - D-048 resolve job (FR-INT-10, FR-PROF-4): statuses + hobby_status events, retries.
  - D-049 profile API: list, add (queues profiling), remove/purge, pairwise, child chips.
  - D-050 archetype fallback (FR-INT-9): six cited archetypes from their own articles; thin
    and unknown hobbies carry the archetype and a one-line invite.
  - D-051 seeds (FR-HOB-2): 381 resolved seeds (DRAFT for Akul), served on the onboarding
    cards; fixed linking's label lookup (Wikidata `mul` labels).
  - D-052 typeahead (FR-HOB-3): seeds then Wikidata, cached a day, Wikidata capped at 1 s.
  - D-053 go deeper / rename (FR-PROF-2): PATCH route, deepen job (next chips + node schema).
  - D-058 seed pre-warm: nightly cron + `make prewarm`, local model only, rule-6 progress
    and stall error (not run yet: ~5.3 h CPU for a cold cache).
  - D-059 full schema in the background after Ready (kept only when richer).
  - Golden linking set (60 strings, DRAFT for Akul; QIDs pinned by `--freeze`) and
    `evals/linking.py`; real-model injection fixture `evals/injection.py` (FR-INT-6).

### Next (backend, while the design is in review)
- Web: chips and search results send their QID (the API takes it since D-058); run the
  first pre-warm overnight; measure FR-HOB-10's 95% seed hit rate after it.
- Web e2e against the real seed chips (the API test checks the chips the e2e picks).
- After M1.5 merges: rebase; migration 0007 revises 0006.


## M1.5: hosted score on all 15 aims, and the key-terms trial (2026-12-28 morning IST)
- **Hosted recall, all 15 tuning aims, 0 pending: 0.653** (`eval-hosted-recover15-all`, a1 + a3, code f0a41b9; precision
  0.911, unreliable; maps 11.7 on average, max 15). The recovery step was developed on the first 7 aims: they score 0.829 (the same maps
  as before, not a second confirmation), the other 8 score 0.499. Overfitting to those 7 is a likely reason: the local model
  scores the two groups the same (0.776 and 0.778). Local on all 15: 0.777.
- **Key-terms trial, SIMULATED on recorded maps (not compiles), tuning aims:**
  | | recall | precision (unreliable) | mean / max map |
  |---|---|---|---|
  | hosted now (recover.v1) | 0.653 | 0.911 | 11.7 / 15 |
  | hosted v1 (terms + stricter picker) | 0.810 | 0.926 | 14.1 / 15 |
  | hosted v2 (one picker also for source headings) | 0.786 | not judged yet | 13.3 / 15 |
  | local now | 0.777 | 0.980 | 10.7 / 15 |
  | local v2 | 0.804 to 0.815 (1 pending) | not judged yet | 13.8 / 15 |
  v2 makes no more model calls than today (it replaces the source coverage call). v1 has doubtful credits: "protective
  immunity" = herd immunity, "Demand Shifts" = shift versus movement, "Antigen Presentation" = antigen.
- **Independent review (2026-12-28), 10 findings; strict readings: now 0.642, v1 0.766, v2 0.750.** v1 and v2 cannot be
  told apart. Neither is adopted. Fixed: the "easier aims" claim, two scoring flaws (D-096), the summary fields of the
  combined report, the map size. Open: ADR-011 allows 5 drafted ideas, the trials add up to 8 from a glossary (needs an
  amendment and Akul's explicit yes at the merge); CPU timing; precision of v2; same-size control; about 10 new
  development aims (these 15 are used up for tuning); harder story negatives. Next: v3, rule fixed in D-096.
  The reviewer doubts that 0.90 is reachable this way (guess for v3: 0.80 to 0.85).
- **Order of work after that run (written 2026-12-28 evening):** (1) judge v3 by D-096's rule; (2) on `m1.5-fixes`, the quiz checker's bar
  (D-104 there): `evals.quiz_check --hosted strong` with `--seed 100` and `--seed 101` (about 18 requests); (3) merge `m1.5-fixes`
  (D-102 to D-108; only `docs/DECISIONS.md` conflicts, tried 12-28) once the unit has ended; (4) record the e2e replies again and run the browser tests: 10 of 11 passed on
  12-28, D-036 fails on recordings from 12-23. The new D-103 browser step has not run yet. Stopping Akul's app needs a yes each time.
- **Finished job, result in D-096 (was armed 2026-12-28, code pinned at 7feb151):** unit `syncbud-m15-v3`, starts Tue 2026-12-29 5:35 AM IST when
  the quota is back: v3 twice, the same-size control, then the judge. Expected finish 6:30 to 8:00 AM IST; if the judge
  runs out of quota it fails loudly and the answers so far are kept. Check: `cat ~/.local/state/syncbud/m15-v3.status`.
  Until it ends: no changes to `services`, `packages`, `evals/*.py` or `evals/golden` in this checkout.
- v3 on local (simulated, half the questions unjudged): mixed; names antigen, antibody, T cells and reversible reaction,
  but adds weak ideas ("Fibonacci Sequence", "String hashing").
- **Still missed in both:** the named Big-O classes, dropping constants, logarithmic time, exponential growth, reversible
  reaction, constant-time lookup, shortage and surplus, modular multiplication. New losses against today: chlorophyll (v1);
  free-body diagram and line of best fit (v2).
- **Scoring flaw found (fixed in D-096):** in v1 the map had "stack overflow" but the judge was never shown it for "stack
  overflow (non-terminating recursion)": only the 4 nearest labels are offered. Reviewer first.
- **Judge on stories (31 new pairs): 26 right, 0 false links, 5 true links missed** (too strict, never too generous).
  The 107 old pairs: 102 of 105 gated right (2 of the 3 wrong are links that scoring overrides anyway).
- **Quota:** both free limits used up for 2026-12-28 (Groq 100 of 100, Cloudflare at our cut-off of 80). Back at 5:30 AM
  IST on 2026-12-29. Scripts and traces: `~/.local/state/syncbud/keyterms/`.

## Current: M1.5 "Recall to 0.90" (branch `m1.5-recall`, rebased onto main after PR #3)

Plan: [docs/plans/M1.5.md](docs/plans/M1.5.md). Autopilot (Akul); hard stops only.

### Active branch (Akul, 2026-12-23: parallel M2 while M1.5 waits on hosted quota)
- 2026-12-25 (Akul's run 2 review, items 1-5): active `m1.5-recall`. Done: run 2 judged
  (partial (7/15 aims) recall 0.581, 0 pending; D-087), quadratics bug fixed (D-087),
  failure-mode merge (D-086), precision judge checked on labelled pairs with a v2 prompt, still
  unreliable until Akul approves the DRAFT labels (D-088). Fix 4: skeleton.v3 on local now.
  Two independent reviews done (21 issues; all fixed except those needing Akul).
- Akul 2026-12-25 23:00 IST: 1A, 2A (13 doubtful links decided; 12-13 not intro), 3A. The 10
  wrong links (rows 1-7, 10, 12, 13) are "not same" matcher pairs and never count in scoring:
  recall re-scored: run 1 partial (7/15 aims, 6 ready) 0.644 -> 0.639 (0.672 was under an older scorer), run 2 partial (7/15 aims) 0.581 -> 0.552, local
  eval 0.739 -> 0.726. Matcher pairs 97/99 (Calvin cycle; "Continuous compounding concept" =
  "exponential growth" still accepted by the judge). Precision splits are by row (test).
  Later: general-background hard negatives in the check split; real check-aim maps at the
  first checkpoint.
- Review 3 (2A/3A changes): 9 issues. Fixed: only the 10 marked pairs override scoring (the
  other "not same" pairs stay validation only); the no-source subset never re-offers a
  rejected label; re-links after a rejection are listed per case for review; exact label text;
  stale notes. Numbers above unchanged after the fixes. Labelled partial: run 1 is partial
  (7/15 aims, 6 ready) too. Not reported before: the local eval's precision moved 0.853 ->
  0.976 when the precision judge changed to v2 (precision stays unreliable); its "before"
  recall is 0.739 under the current scorer (0.753 under the old one). Open for Akul: aliases
  in aims.jsonl that create rejected links ("upper bound", "shift in demand/supply",
  "interest on interest"); the matcher pair gate runs without aliases; 2 new re-links;
  "applications"/"comparison" wording in the precision prompt vs the approved labels.
- D-089 (decided by me; Akul delegated all such choices, rule C replaced 23:20 IST): 3
  aliases removed, 4 more wrong links blocked, Calvin cycle re-link accepted. Recall now:
  run 1 partial (7/15 aims, 6 ready) 0.611, run 2 partial (7/15 aims) 0.552, local eval 0.713.
- Review 4: 8 issues; fixed 6 (D-090: one label credits one idea unless it names several,
  Calvin acceptance reversed; "net force" link rejected; "evidence" alias removed; tests; notes
  and PROGRESS numbers), recorded 2 as follow-ups (review doubtful misses; containment word-set
  leniency). Judge noise across runs noted. Recall now: run 1 partial (7/15 aims, 6 ready)
  0.583, run 2 partial (7/15 aims) 0.552, local eval 0.702.
- Fix 4 (skeleton.v3) measured on local and REJECTED (D-091): recall 0.716 -> 0.668 on the
  same 14 aims. Hosted v3 job not armed. Next session: matcher pairs for "activation/
  production" labels, rescore follow-up questions, v4 prompt, eval-smoke rerun before push.
- 2026-12-26 (IST evening): most misses are LOST BY CONSENSUS, not by the prompt: the idea is in
  a draft but only one draft names it. New step `recover` (D-092, code committed): the model
  reviews dropped draft ideas and picks at most 5 within the cap. Spike on recorded drafts
  (simulated, not a full compile): hosted partial (7/15 aims) recall 0.552 -> 0.833, local
  0.702 -> 0.777, precision not lower (still unreliable), maps about 2 concepts larger. Two
  credits are doubtful (see D-092). Review 5: 14 issues, main ones fixed, rest listed there. rescore follow-ups fixed (09ed5b1).
- Akul (2026-12-26): follow the reviewer: trial, SRS unchanged (ADR-011). Next, in the reviewer's order:
  score the local run; CPU timing (D); all 15 hosted aims (C, quota from 5:30 AM IST); merge question
  (E); human check (H), stability (G), held-out last (F).
- (Older) Active: `m2-hobbies` (since 08:00 UTC 2026-12-24): Akul's design review fixes, while
  M1.5 waits for the next hosted window (00:00 UTC 2026-12-25).
- Hosted run 1 (2026-12-23): partial (7/15 aims), mean 0.644 over the 6 ready; not the hosted
  recall. Analysis: docs/analysis/hosted-vs-local-2026-12-23.md (Cloudflare replies truncated
  by reasoning tokens; gpt-oss drafts coarser than qwen's).
- Fixes 1-3 done (D-041, 93f8c0c). Fix 4 in progress (D-042): precision, map size, cap 15,
  judge.v4 committed (07dba85, local until its judge decisions exist); skeleton.v2 being
  re-recorded on local.
- Today's hosted calls: Groq 79, Cloudflare 76 (3 for the D-041 low-effort check). Both at
  the 80% stop: nothing hosted until 00:00 UTC.
- At 00:00 UTC, in order: (1) judge.v4 + precision decisions for the v1 baselines (local
  eval-smoke, hosted partial) and the matcher pairs; push 07dba85 with them; (2) score the
  local v2 record; (3) hosted run 2 = fixes 1-3 with prompt v1 on run 1's 7 aims (paired,
  "partial (7/15)"); then fix 4 on all 15 hosted tuning aims.
- When the day's hosted quota is spent and nothing local is left: switch to `m2-hobbies`
  (backend only until the design review). One thing at a time; never two Docker stacks.

### Akul's app test, "Ramayana" (2026-12-27, local model, 7 concepts, 8.8 min on GPU): "okayish, not up to the mark"
- **Quiz items with more than one right choice** (worst): "Which character is a main character?" offers both Rama
  and Sita; "Which moral value is central?" offers duty, loyalty and righteousness, all in the concept's relations.
- **Wrong quiz fact:** an item's key says Hanuman is not a main character.
- **Empty concept and questions:** "Plot Structure" teaches that the story has a beginning, middle and end.
- **Missing ideas:** Rama's exile only inside another concept; Hanuman and the search, Lakshmana, Kaikeyi's
  demand, the vanara alliance and bridge, Valmiki, the seven books: no concept.
- **Garbled words:** "Ramaythan", "Ram-than".
- Idea to test first (no model call, so no CPU time added): reject an item when another choice also satisfies the
  concept's stored relations, or is the key of a near-identical question. Not covered by the recall metric.
  Code only after the `syncbud-m15-adr011` job. Never a golden or held-out aim (Akul saw its output).

### Running jobs (CLAUDE.md rule 6; read the log first when past the expected finish)
- **CPU timing after D-111: MET**, worst 17.8 min (Big-O), limit 22 (29 Dec, 10:04-10:54 PM IST). Browser recordings made again, 11 of 11 browser tests pass.
- **Key-terms v3 (D-096), done 29 Dec:** 0.784 and 0.802 against 0.653 now and 0.631 for the fair control: rule met in a simulation, not adopted; own later PR.
- **Local recall after D-109:** 0.790 (0.777 without one doubtful credit); target 0.90 not met.
- **Next:** judge the 26 hosted "before" answers (ADR-011 C), validate the precision judge or do the human check, final CI checks and review, then the PR.
- **CPU timing (ADR-011 D), run 1: FAILED** (20.8 min at 13 concepts, 22.3 at 15, Big-O timed out; D-093).
- **CPU timing, run 2 (after D-093): PASSED narrowly**, worst 20.9 min at 15 concepts, limit 22 (ADR-011 D).
- **CPU timing after D-108: MISSED**, worst 25.8 min, limit 22 (28 Dec, 9:32-10:49 PM IST). Speed-up D-109 is built; new timing needs the app off.
- **Browser recordings made again after D-108:** 11 of 11 browser tests pass (28 Dec, 10:52 PM IST).
- **To do:** "Recursion" and "Bayes' theorem" have old browser recordings and end incomplete; the tests do not check them. All 30 seed maps are also made again: about 10 h on CPU.
- **NOW (1:55 PM IST 2026-12-27):** attempts 1-2 done: 13 of 15 aims complete in report a1 (a2 found no quota). The unit
  is re-armed with `m15-adr011-last2.sh` for **modular-arithmetic and vaccines only**: 5:35 AM IST 12-28 (expected
  5-20 min), again 1:45 PM; report a3. Reason: Cloudflare-recorded replies miss when Groq is tried first, so a full
  re-run would re-spend quota. Score a1 (13) + a3 (2) together, same code f0a41b9.
- **Branch `m1.5-fixes`** (worktree `~/dev/syncbud-fixes`): review 8 minors and D-094. Merge into `m1.5-recall` only
  after the unit ends.
- **Hosted, all 15 aims (ADR-011 C), unattended:** user unit `syncbud-m15-adr011`, re-armed after a laptop
  shutdown; attempt 1 started 11:26 AM IST 2026-12-27 (expected end by 12:55 PM IST, earlier if the quota runs
  out). Next attempts 1:45 PM IST 12-27, then 5:35 AM and 1:45 PM IST 12-28, until 15 maps are complete (about two days of
  quota). Status: `cat ~/.local/state/syncbud/m15-adr011.status`; log `m15-adr011.log` beside it. Pinned
  to f0a41b9: **do not change code under services/, packages/ or evals/*.py while it is armed**; it stops loudly.
  Reports evals/reports/eval-hosted-recover15-a1..a4.json, to be judged after.
- **Local re-recording after D-093** (GPU): DONE 12:03 AM IST 2026-12-27 (exit 0). 15/15 ready, details 100%, every
  concept label equal to the scored run; replayed offline: recall 0.777. Report
  evals/reports/eval-record-recover-local-d093.json.
- **Open before a push:** `make eval-smoke` still FAILS, on the matcher suite only (types, red and aims pass
  one by one): 5 labelled pairs from D-089/D-090 never got a judge answer (quadratic formula; force x2;
  exponential growth; carbon dioxide fixation). Ask them with the hosted judging batch after the
  `syncbud-m15-adr011` job (`evals.rescore --pairs --mode record`), not before: they share its quota.
  e2e recordings may also need remaking; e2e not run on the final code.
- Local recovery run: DONE, 15/15 ready, recall 0.702 -> 0.777 (D-092). Hosted: 7-aim report 0.829
  (0.800 without one doubtful credit); the final-code run stopped at 2 of 7 on the daily limits.
  Next hosted window 5:30 AM IST 2026-12-27.
- Local skeleton.v3 recording (fix 4): DONE 18:49 UTC 2026-12-25 (12:19 AM IST 12-26), 14/15
  ready + photosynthesis partial; rejected (D-091). Nothing armed. No jobs running.
- M1.5 hosted run 2 (unattended unit `syncbud-m15-run2`): DONE 00:14 UTC 2026-12-25, 7/7 aims.
- **M1.5 hosted run 2, unattended** (Akul, 2026-12-24): user systemd unit `syncbud-m15-run2`, armed 17:27 UTC. Starts 00:05 UTC 2026-12-25 (kernels, then the run-2 command; recorded aims replay free). Expected finish about 00:50 UTC; if aims are still missing on daily limits, one retry at 08:15 UTC (expected by 09:00 UTC), then it stops. Log `~/.local/state/syncbud/m15-run2.log` (heartbeat every 5-10 min), harness log `m15-run2-harness.log`, one-line state `m15-run2.status`. Report `evals/reports/eval-hosted-run2-2026-12-25.json`, not judged yet (judge in one batch; report as partial (7/15)).
- Before that, none running. Hosted run 2 (fixes 1-3, prompt v1, record mode) 07:52-07:59 UTC 2026-12-24:
  recorded bayes, binary-search, supply-demand (ready) and recursion (partial); stopped cleanly
  on both providers' daily limits (D-061 follow-up). Left: compound-interest, quadratics,
  newton-2 at the next window (00:00 UTC 2026-12-25; recorded aims replay free). Not a
  recall number until all 7 are in (then judge in one batch).
- M2 pre-warm finished 06:06 UTC: 381/381 cached, 97.6% ready (m2 PROGRESS).
- Hosted run 2 (00:13-00:28 UTC 2026-12-24) failed 5/7 aims on daily quota:
  Groq's 200K tokens/day was spent by the judge rescore; Cloudflare's 10K neurons ran out after
  57 calls. Discarded (D-061; budget now counts tokens and neurons). Next hosted window: Groq
  tokens recover about 00:30 UTC 2026-12-25 (rolling), Cloudflare at 00:00 UTC.
- Earlier: (Local skeleton.v2 re-record finished 21:05 UTC: 15/15 ready, details 1.0, mean map
  size 7.3 vs 8.9 under v1, max 12; no hosted calls; 162 judge questions queued. Recall
  before the judge (lower bound, auto matches only): v1 0.357, v2 0.433. Uncommitted:
  cassette + VERSIONS bump, committed with the judged eval-smoke after 00:00 UTC.)

### Done
- 2026-12-23: rebased onto main (squash of PR #3), force-pushed with lease (Akul-approved).
- D-033 confirmed by Akul. D-035 leakage guard with tests and a harness check; eval-smoke
  still 15/15 ready, details 1.0, recall 0.753, no leaks.
- Held-out aims (D-034, DRAFT), `--aims-file`, calls-per-compile baseline (14.1 served).
- D-036 (blocking ADR-007 condition) done: "preparing" concepts + background fill job
  (migration 0006), tests in core/worker/API/integration/web/e2e; e2e 11/11, integration 6/6.
- D-037 (ADR-007 condition b) done: cache before any model call; cached aims open in
  0.5-2.6 s CPU-only (exact, n=13; near 2.6 s warm). eval-smoke unchanged (15/15, 0.753).
- ADR-006 accepted (option A; tofu default kernels_apparmor = complain).
- D-035 fixed per Akul: reference sources for all 25 aims (8 partial, 4 course-level, none
  unsourced); error only when a compile source is the aim's own reference; allowed sources in
  data/config/compile_sources.yaml. Held-out set reviewed and frozen (D-034, hash test).
- D-038: Cloudflare gpt-oss-120b is the second hosted provider (tested: 1 request, 7.9 s).

### Next
- Call cuts (batch RubricItems first), hosted baseline when Groq quota allows, then spikes.

## Merged: M1 Aim Compiler, kernels and plain loop (branch `m1-aim-compiler`)

Plan: [docs/plans/M1.md](docs/plans/M1.md) · decisions: [docs/DECISIONS.md](docs/DECISIONS.md).
Akul: autonomous run, no approval stop; deploy prepared only.

### Running jobs (CLAUDE.md rule 6; read the log first when past the expected finish)
- None.

### Done
- ADR-007 accepted with conditions: uncached local CPU compile 859-1293 s (n=6), p95 22 min (background); first
  progress 0.3-1.4 s. D-031 cut timeouts 13 -> 6; D-032 split retry fixes 72% silent detail fallbacks;
  maps with leftovers are "partial" (migration 0005), eval-smoke gates details_complete = 100%;
  per-concept "preparing" + background fill and the learner-facing targets are blocking M1.5.
- Plan and decision log written (D-001 to D-015 so far).
- Schemas: 45 JSON Schemas; source schemas also ship in the Python package (`load_schema`).
- Kernels: `math` (12 families x 3 surfaces, SymPy/Fraction, safe answer parsing), `code`
  (nsjail harness, settrace trace, differential FR-KER-6), `POST /run`. Seccomp profile =
  Docker default + namespace syscalls; `make kernels-smoke` 12/12 in the container.
  ADR-006 (AppArmor + host setup) PROPOSED, needs Akul.
- Router: LiteLLM transport (lazy import), hosted budget 8 s then local (NFR-REL-1), 80% cut-off
  (NFR-COST-1), one repair retry, LLM + HTTP cassettes, 6 versioned prompts with `<data>` wrapping.
- Worker split in two roles (D-010): compile ~310 MB, retrieval ~370 MB (measured).
- Retrieval: uploads (magic-byte sniffing, pypdf), Wikipedia client, chunking, fastembed
  embedder/reranker (lazy), hybrid search with RRF; in-memory store (Postgres in step 6).
- Compiler: LangGraph pipeline, consensus, deterministic repair, heading coverage, code
  differential, cache (D-011 source kinds, D-012 compiler shape).
- API + store: migration 0002 (13 tables, HNSW + tsvector), Postgres learning store, uploads
  (raw body, D-013), aims, map, concepts, actions, rate limits, SSE compile progress (D-014).
  Worker roles wired in compose (`worker`, `worker-retrieval`); `make test-integration` 3 pass.
- Web: ScenarioCard, ConceptGraph, TraceStepper, CodeBlock in the zod gate + catalog; aim
  composer with notes upload, Home aims list, aim page (live progress, map, sources), concept
  page (teach card + loop); onboarding submits the aim. 44 vitest (fast-check fuzz), line
  coverage 90.8% (gate 70%), `next build` ok (D-015). e2e spec updated, not yet run on stack.
- Evals: DRAFT golden sets (15 aims / 40 aim types / 30 red team), harness (`evals/harness.py`,
  replay/record/live; kernels via the real sandbox), shared gates module. First run found two
  real bugs, both fixed (D-017): Ollama 500s on regex `pattern` grammars; output budget larger
  than the 4096 context made the 4B model loop. `make eval-smoke / eval / eval-record`.
- ADR-002 runs exposed: string lengths in grammars (1.4 tok/s), Ollama OOM at 3 GB (q8 KV fix),
  Wikipedia query = whole aim (topic extraction), one-line model code (clean-up), and grammar
  keys in alphabetical order (D-019: JSON mode + schema in prompt, grammar on the repair).
- ADR-002 accepted: qwen3 4B (types 0.95, red 30/30, recall 0.72 < 0.90 target). Per Akul's
  rule: optional free Groq tier for compilation (off without a key; `make eval-hosted`).
- ADR-008 (Akul's decision): notes stay local unless the learner opts in; migration 0003,
  PATCH /v1/me/settings, composer toggle + notice, SRS FR-AIM-1 / NFR-PRIV-2, ZDR step.
- Working rules added (PROMPT.md 1.7, CLAUDE.md); docs/LESSONS.md seeded; M1 pre-mortem with
  spikes in docs/plans/M1.md; ADR-002 lists 5 ways to reach the 0.90 target.
- ADR-009 aim seeds: data/seeds/aim_seeds.yaml (30, DRAFT), migration 0004 (seed rows, system
  user), nightly ARQ cron 03:00 UTC + `make seed-aims`, provenance and tier upgrades,
  background calls wait for Groq minute windows. Seed-match spike 9/18 → 17/18 at 0.92.
- Akul's ADR-002 decisions (2026-12-21): coverage check approved, larger local model declined,
  more hosted capacity approved, distillation deferred to M6. Built: Cloudflare Workers AI as
  the second free tier (D-022; only provider of 8 that qualified), coverage check from source
  headings (D-023), paired recall in the harness, Wikipedia 429 retry.
- Integration suite green on Postgres (5/5); migrations 0003–0004 round-trip.
- Local recording (all grounded after fixes): recall 0.64. Hosted (`make eval-hosted`, Groq):
  0.585 vs local 0.707 on the same 9 aims; Groq ran out after ~9 aims/day. Both miss 0.90.
- Root cause: drafts copied the Wikipedia outline; second page often off-topic. Spikes on 5
  aims: prompt-only 0.653 (dropped); one best-title page + drafts without Wikipedia passages
  0.813 → adopted as D-025 (committed). Fixed on the way: Ollama OOM (D-024), Wikipedia
  errors in HTTP 200, network retry, ungrounded aims counted as errors, `.env` parsing.
- D-025 local recording of all 15 aims done (old matcher 0.727). Golden aims reviewed and
  approved by Akul (aliases, content changes; REVIEW.md). New recall matcher (D-026: strict
  containment, embedding >= 0.95, gpt-oss-120b judge 0.60-0.95, per-question decision cache,
  91 labelled pairs). Main-topic Wikipedia page wins (D-027, fixes vaccines). Consensus falls
  back below 60% of the median draft (D-028, binary-search 0.17 -> 0.40). Workers survive a
  slow Redis connect (D-029).
- Re-score done (approved set, batched gpt-oss-120b judge, 277 decisions): local D-025 0.753,
  local pre-D-025 0.616, hosted pre-D-025 0.514 vs 0.90 (ADR-002). Matcher 89/89 (D-033).
- eval-smoke: 15/15 ready, details_complete 1.0 (quadratics + supply-demand re-recorded for the
  D-032 split retries). e2e 10/10. Kernels smoke, lint, mypy, unit + integration tests green.
- PR #3 open, CI green (15/15 checks). M1.5 started on branch m1.5-recall.
- Hard stops for Akul: Cloudflare token + account id (optional); GitHub/cluster secrets and
  deploy steps; `SYNCBUD_HTTP_USER_AGENT` in deploy config if wanted. Groq key + ZDR: done.
- Infra prepared (D-016): OpenTofu (validated), cloud-init, k8s base + prod overlay
  (kubeconform clean), manual `deploy.yml` (actionlint clean), CI infra job, deploy steps doc.
- Test-only answer key for the browser loop e2e (D-018); `learning.spec.ts`; `make up-e2e`.
- Docs: THIRD_PARTY (139 py / 466 js, all free), VERSIONS, CLAUDE gotchas, README, `make model`.

### Next (in order)
1. ~~Schemas~~  2. ~~Kernels + seccomp~~  3. ~~Router + prompts + cassettes~~ (ADR-002 with
   evals in step 8)  4. ~~Retrieval~~
5. ~~Compiler~~  6. ~~API + migration~~  7. ~~Web~~  8. ~~Evals: finish ADR-002 comparison →
   record 15 aims with the winner → record e2e cassettes via the stack → ADR-007 CPU timing~~
9. ~~Infra (prepared)~~  10. ~~Run e2e on stack, docs/demos/M1.md~~, push, PR, CI green, report

## M0 review fixes (merged, PR #2)

## M0 Foundations (merged, PR #1)

Plan: [docs/plans/M0.md](docs/plans/M0.md)

### Done and verified
- Monorepo: uv workspace (Python 3.12), pnpm workspace (Node 24 via fnm).
- `packages/schemas`: 21 JSON Schemas, Pydantic + zod codegen, round-trip tests (56 py, 53 ts).
- Spikes: A2UI v1.0 processor (needs our zod gate), AG-UI 1.0 events, nsjail in a non-root read-only container.
- `services/core`: A2UI validation + AG-UI ACTIVITY_SNAPSHOT helper.
- `services/api`: guest bearer JWT, `/v1/me`, stream tickets (60 s, single use), SSE, onboarding mock categories + progress, health/ready/metrics, Alembic 0001 (users, onboarding_runs, pgvector).
- `services/worker`: ARQ ping job. `services/kernels`: nsjail argv + smoke (5/5 PASS in compose).
- `apps/web`: onboarding (5 steps, loadout bar, versus), hobby drawer, Home with live stream, A2UI adapter + `/dev/a2ui` demo. eslint, tsc, 19 vitest, `next build` pass.
- Docker images for api, worker, kernels, web. `docker-compose.yml` (CPU only) + `docker-compose.gpu.yml`. Makefile.
- ruff, mypy strict (60 files), pytest all green. `make up`: all 7 services healthy. Migration, integration test, worker ping, SSE verified.

- e2e: 9 Playwright + axe tests pass (chromium + mobile drawer), 3 runs in a row. Fixed a real mobile bug: the drawer is now portalled to <body>.

- CI workflow (native `ubuntu-24.04-arm` image builds, gitleaks, CPU-only e2e) + docs/ci.md.
- Docs: README, CLAUDE.md, THIRD_PARTY.md, schemas README, ADR-001 spike results, VERSIONS.md, docs/demos/M0.md.
- `make up-gpu` verified (Ollama on CUDA, RTX 3050); `make bench` refuses while GPU is active.

- PR #1 open (https://github.com/aam2k6/syncbud/pull/1). CI green: all 14 jobs, including CPU-only e2e and native arm64 image builds.

### Waiting
- Akul's review of PR #1. Nothing starts on M1 until approved.

### To flag in the M0 report
- @vitest/coverage-v8 needs approval for web coverage gates (M1).
- `onboarding_runs` table added in M0 to store step timings.
- ESLint 9 is deprecated, but Next's plugins don't support 10 yet.
- Starlette warns that httpx is deprecated in TestClient ("httpx2").
- nsjail needs seccomp/AppArmor unconfined; custom profile planned for M1.
- Plain-text schema fields forbid `<`, `>` and `://`.
- Redis has no host port (6379 was taken on the dev machine); host ports are configurable in `.env`.
