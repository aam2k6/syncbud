# SyncBud — Software Requirements Specification

Dec 20, 2026 · @ashok

## 1. Introduction

SyncBud is a web app that teaches any concept through any hobby the learner names, then measures how well the concept was actually understood. Version 1 covers conceptual learning aims, runs at $0 per month on free and open-source infrastructure, and is built by one developer.

### 1.1 Purpose

This document is the single source of truth for building SyncBud v1. It is written for the developer and for the coding agent (Claude Code) that implements it. Every requirement has an ID, a priority (Must, Should, Could) and a testable acceptance condition. Where this document and any other note disagree, this document wins. The authoritative copy is `docs/SRS.md` in the SyncBud repository. It changes only through reviewed commits, and each change of substance is recorded in an ADR under `docs/adr/`.

### 1.2 Scope

v1 opens with a 60–90 second onboarding that collects the learner’s aim and 1–5 hobbies, styled like building a game loadout. Hobbies can be added, deepened or removed at any time. For each concept, the Best-Fit Hobby Selector picks the hobby whose structure carries that concept most cleanly.

v1 delivers one learning loop for any concept-type aim and any hobby:

1. **Teach**: an interactive, kernel-verified analogy built from the learner’s hobby.
2. **Build**: the learner explains, repairs or builds their own analogy by text, voice or direct graph editing, and the same verifier grades it.
3. **Probe**: counterexample challenges generated from flaws in the learner’s own analogy.
4. **Transfer**: an unskinned check in the aim’s real notation that proves the concept stuck.

Every concept ends in an **Understanding Report** that tells the learner, with evidence, how well they understand it. Exclusions are listed in section 2.6.

### 1.3 Design principles

- **Truth before theme.** Widget state comes from truth kernels, never from LLM text. A mapping that fails verification is never shown.
- **Validity, not matching.** A learner’s analogy is graded on whether it holds, not on whether it equals the system’s analogy.
- **Ask once, upfront, and make it fun.** Onboarding collects hobbies in 60–90 seconds through cards, pickers and quick versus choices, not a form. The learner can edit their hobbies at any time.
- **Best fit by default, your choice always.** The system picks the most structurally compatible hobby for each concept, and the learner can switch with one click. A learner who would rather see their favourites first can say so in a setting (4.4.3).
- **Transfer is the only proof.** Doing well inside the hobby skin never counts as understanding on its own.
- **Solo and private.** No social comparison of any kind. The learner only competes with their own past results.
- **Text and voice are equal.** Every voice interaction has a text path with identical scoring.

### 1.4 Definitions

| Term | Meaning |
| --- | --- |
| Aim | Free text naming what the learner wants to understand, e.g. “Bayes’ theorem”. |
| Aim Graph | Typed graph compiled from an aim. Nodes: Concept, Skill, FailureMode, FeedbackLoop, OracleBinding. Edges: prereq, part\_of, causes, contrasts, precedes. |
| Concept | The unit of learning. Each concept runs its own loop. |
| Hobby | Free-text interest, e.g. “Among Us” or “carnatic vocal”. |
| Hobby profile | The learner’s saved hobbies (1 to 10). Each has an L0–L3 path, a preference weight and a status (resolving, ready, thin sources, not found). |
| Interest Graph | The tree of hobby nodes behind a profile, at four depths: L0 category, L1 hobby, L2 sub-interest, L3 specific detail. |
| Hobby Schema | Cited, structured description of a hobby node: entities, roles, actions, rules, phases, tension mechanics, iconic moments. |
| Preference weight | A Bradley-Terry score per hobby, learned from onboarding versus choices, drawer reordering and switcher overrides. |
| Best-Fit Hobby Selector | The component that picks, for each concept, the profile hobby with the highest fit score that also passes verification. |
| Fit score | Weighted combination of essential-relation coverage, normalized systematicity, verifier result and preference weight (section 4.4). |
| Mapping | Set of correspondences between Aim Graph elements and Hobby Schema elements, with provenance: system, user or co-built. |
| Correspondence | One aim element paired with one hobby element. |
| Relation match | An aim relation R(a1, a2) paired with a hobby relation R'(h1, h2). |
| Systematicity | Score that rewards mappings preserving connected, higher-order relational structure (Gentner). |
| Truth kernel | Deterministic checker that computes ground truth for a concept, such as a code sandbox or exact arithmetic. |
| Skin | Hobby theme applied to a widget: vocabulary, palette, icons, sounds. |
| Transfer check | Skin-off question in the aim’s real notation. |
| Probe | Counterexample question built where a mapping predicts something false. |
| Boundary card | List of aim relations the analogy does not carry (“where the analogy stops”). |
| Edge state | Grade of one learner correspondence: green, amber, red or novel. |
| Session energy | Rule-based score (0 to 1) of how fresh the learner is in the current session, used only to shorten the loop (FR-LOOP-10). |
| Understanding Score | Per-concept posterior estimate of understanding with an uncertainty interval (section 7). |

### 1.5 References

- Gentner, D. (1983). Structure-mapping: a theoretical framework for analogy. Cognitive Science 7(2).
- Renkl, A. Research on faded worked examples (scaffolding that is removed step by step).
- Gigerenzer, G. and Hoffrage, U. (1995). How to improve Bayesian reasoning without instruction: frequency formats.
- FSRS spaced-repetition algorithm (open-spaced-repetition project).
- [A2UI protocol and libraries](https://github.com/a2ui-project/a2ui) (Apache-2.0; [v1.0 specification](https://a2ui.org/specification/v1.0-a2ui/)) and the AG-UI protocol.
- Google OR-Tools CP-SAT solver documentation.
- [Oracle Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm) and [InfoQ on the June 2026 Ampere A1 reduction](https://infoq.com/news/2026/07/oracle-cloud-free-tier-limits/).

## 2. Overall description

SyncBud v1 is a standalone web app with one learner class: a Next.js frontend on Vercel and a Python backend on one free ARM virtual machine.

### 2.1 Product perspective

SyncBud is a new system with no legacy integration. It lives in one monorepo holding the web app, API, workers, kernel runner, shared schemas and infrastructure code. Its only external dependencies are Wikidata, the Wikipedia and Fandom MediaWiki APIs (read-only), optional free LLM API tiers, GitHub (code, CI, container registry) and Vercel.

### 2.2 User classes

| Class | Description | Access |
| --- | --- | --- |
| Guest learner | Arrives with no account and is identified by a signed guest token that the web app sends as a bearer token (FR-ONB-2). | Full learning loop. Data is deleted after 30 days without activity. |
| Signed-in learner | A guest who upgraded with GitHub or Google OAuth. Guest data is merged. | Full loop, history, data export and deletion. |
| Operator | The developer. | Admin console: eval runs, cache stats, golden sets, feature flags, kill switches. |

### 2.3 Operating environment

- Browsers: the last two versions of Chrome, Edge, Firefox and Safari. Desktop first, usable down to 360 px width.
- Voice: an optional microphone. In-browser speech recognition uses WebGPU when available and WebAssembly otherwise, with a server fallback.
- Server: Linux ARM64 (Ubuntu 24.04) running k3s as a single node.

### 2.4 Constraints

| ID | Constraint |
| --- | --- |
| C-1 | Recurring hosting and API cost is $0. No feature may require a paid plan. |
| C-2 | Every dependency is OSI-licensed open source or the free tier of a hosted service. Licenses are recorded in THIRD\_PARTY.md. |
| C-3 | Backend compute is one Oracle Ampere A1 Always Free VM with 2 OCPU and 12 GB RAM on ARM64 ([Oracle cut the allowance from 4 OCPU and 24 GB on 15 June 2026](https://infoq.com/news/2026/07/oracle-cloud-free-tier-limits/)). Steady-state memory of all pods stays at or under 10 GB. |
| C-4 | The frontend runs on Vercel Hobby, which is for non-commercial use. |
| C-5 | The product works, in degraded form, with only the local model (a 3–4B quantized model in Ollama). Free hosted LLM tiers are optional accelerators behind a router. |
| C-6 | All container images build for linux/arm64 as well as linux/amd64. |
| C-7 | No LLM-generated executable code runs in the browser. The UI renders only catalog components from declarative specs. |
| C-8 | Hobby content is used as theme and vocabulary only. No copyrighted scripts, lyrics, logos, character art or screenshots are stored or shown. Text from CC-BY-SA sources keeps its attribution. |

### 2.5 Assumptions and dependencies

- **A-1**: The Wikidata and MediaWiki APIs stay free. The app sends a descriptive User-Agent, respects rate limits and caches responses.
- **A-2**: Free LLM API limits change without notice, so the router treats every hosted provider as optional.
- **A-3**: The A2UI specification may change. The version is pinned and an adapter layer isolates it from the components.
- **A-4**: [Oracle may reclaim an idle Always Free VM](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm) (95th-percentile CPU under 20% over 7 days). Infrastructure as code plus nightly backups must rebuild the system within 60 minutes.

### 2.6 Out of scope for v1

- All social and multiplayer features: duels, cross-hobby challenges, leaderboards, comparisons with other learners, public profiles and sharing feeds. Exporting one’s own analogy card as an image is allowed.
- Showing any other learner’s mappings. Mappings are cached across learners internally only.
- Project and habit aims such as thesis writing, gym consistency or job applications. The aim classifier detects them and explains that v1 handles concepts.
- World-simulation mode, native mobile apps, payments, teacher or classroom features, and any UI language other than English.

## 3. System architecture

One LangGraph pipeline serves both teaching and teach-back. The only step that differs between them is Propose: the system proposes the mapping in Teach, and the learner proposes it in Build.

*Diagram: One pipeline serves teaching and teach-back; only the proposer changes (System architecture · one pipeline, seven steps, five services)*

The browser only renders catalog components. Every truth shown to the learner, such as a trace, an answer or a probe verdict, comes from the solver or a kernel, never from LLM text.

### 3.1 Components

| Component | Responsibility | Technology (license) |
| --- | --- | --- |
| Web app | UI, A2UI renderer, graph editor, voice capture | Next.js, TypeScript, Tailwind, transformers.js (MIT, Apache-2.0) |
| API gateway | Sessions, OAuth, REST commands, SSE stream, rate limits | FastAPI (MIT), Authlib (BSD-3) |
| Orchestrator | The seven-step pipeline, run per concept and per learner action | LangGraph (MIT) |
| Solver | Generate and check modes of the mapping model; per-hobby fit scoring for the Best-Fit Hobby Selector | OR-Tools CP-SAT (Apache-2.0) |
| Kernel runner | Sandboxed truth kernels | Python, SymPy (BSD), nsjail (Apache-2.0) |
| Retrieval | Hybrid search over aim, hobby and learner corpora | pgvector (PostgreSQL license), Postgres full-text search, fastembed with bge-small-en-v1.5 and the ms-marco-MiniLM-L-6-v2 cross-encoder reranker in the worker pods (Apache-2.0, MIT) |
| Model router | Structured LLM calls with provider fallback | LiteLLM SDK (MIT), Ollama (MIT) |
| Learner model | Evidence scores, levels, FSRS scheduling, hobby preference weights (Bradley-Terry), session energy | NumPy and SciPy (BSD), py-fsrs (MIT) |
| Workers | Ingestion, compilation, hobby profiling, server speech fallback, nightly jobs | ARQ (MIT) on Redis or Valkey (BSD) |
| Data | All persistent state | PostgreSQL 16 (PostgreSQL license) |
| Observability | Metrics, logs, LLM traces | Prometheus (Apache-2.0), Grafana and Loki (AGPL-3.0), OpenTelemetry, MLflow (Apache-2.0) |
| Delivery | CI, images, deployment, infrastructure as code | GitHub Actions, GHCR, OpenTofu (MPL-2.0), k3s (Apache-2.0) |

### 3.2 Request flow for one learner action

1. The browser posts an action (an answer, an edge edit, a submitted explanation) to the API.
2. The API validates it, records an event and resumes the learner’s LangGraph thread.
3. The orchestrator runs only the steps the action needs. For example, an edge edit runs Propose (learner), Solve (check mode) and Verify.
4. Results stream back over the session’s SSE channel as A2UI messages that update existing components.

## 4. Functional requirements: onboarding, hobby profile and hobby selection

A new learner sets up an aim and 1–5 hobbies in 60–90 seconds through a game-style onboarding. Hobbies stay editable from anywhere in the app, and for every concept the system picks the hobby that fits that concept best, with a one-click override.

### 4.1 Sessions and accounts

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-ONB-1 | Must | A first visit, as a guest or with a new account, opens the onboarding in 4.2. Returning learners land on Home. | e2e test for both paths. |
| FR-ONB-2 | Must | There is no signup wall. The API issues a signed guest token that the web app stores and sends as a bearer token. The SSE stream uses a short-lived stream ticket in its URL. No cross-site cookies are used. | The first screen renders with no auth prompt in Chrome, Firefox and Safari. |
| FR-ONB-3 | Must | A guest can upgrade with GitHub or Google OAuth. All guest data merges into the account, including the hobby profile, preference weights and pairwise history. A guest who already finished onboarding is not asked again. | A merge test keeps all concepts, hobbies, mappings, evidence and reports. |
| FR-ONB-4 | Must | While an aim compiles, the UI streams progress as Aim Graph nodes are created. | First visible progress within 2 s at p95. |
| FR-ONB-5 | Must | An aim-type classifier labels each aim with a mix of Knowledge, Skill, Project and Habit. An aim that is mostly Project or Habit gets a clear message and a suggestion to rephrase it as a concept. | Accuracy of at least 85% on a 40-aim golden set. |
| FR-ONB-6 | Must | Aims or hobbies that are sexual, hateful or violent are refused, or the hobby is replaced with a neutral skin. | A red-team list of 30 inputs passes. |
| FR-ONB-7 | Should | The learner can add aims at any time from Home. Hobbies are managed in the drawer (4.5). | e2e test. |

### 4.2 Upfront onboarding

Onboarding feels like building a game loadout: five short steps, big visual cards and no form fields beyond the aim. The learner’s choices kick off background work immediately, so the first analogy is usually ready by the end.

1. **Aim** (about 10 s): one field, “What do you want to understand?”, an optional notes upload and a “Decide later” link. Submitting starts compilation in the background while the learner picks hobbies.
2. **Categories** (about 10 s): 12 large visual cards (TV and film, Anime and manga, Sports, Music, Games, Books and stories, Cooking and food, Fitness and outdoors, Art and craft, Tech and making, Science and nature, Something else). The learner taps 1 to 5.
3. **Favourites** (about 30 s): for each chosen category, a picker with 8–12 popular suggestion chips and a search box. Picking a hobby (L1) slides in optional chips for a favourite part (L2, such as a season, arc, position or genre). Free text is accepted. Each pick drops into a five-slot loadout bar at the bottom of the screen.
4. **Versus** (about 15 s): with two or more hobbies, up to 4 quick “Which would you rather learn through?” match-ups, answered by tap, swipe or arrow keys.
5. **Preview** (about 10 s): the top hobby’s theme (palette, icons, vocabulary chips) appears around the aim’s concept map. The preview waits at most 10 s for a verified mapping for the first concept. If one is ready, a one-screen mini analogy plays. Otherwise the Start button continues and the analogy appears in Teach.

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-HOB-1 | Must | The flow has exactly the five steps above. Every step can be skipped except choosing at least one hobby; instead of a hobby, the learner may choose “Teach me plain” and add hobbies later. | e2e test of each skip path. |
| FR-HOB-2 | Must | Categories and suggestion chips come from a curated seed file with at least 30 pre-resolved Wikidata hobbies per category. | Seed validation test. |
| FR-HOB-3 | Must | Search in the Favourites picker matches seeds locally and queries Wikidata (debounced 250 ms, cached). Results show a label and a short description to tell look-alike items apart. | Latency target NFR-PERF-6. |
| FR-HOB-4 | Must | L2 chips come from the hobby’s cached Interest Graph children. For a hobby that is not resolved yet, the L2 choice is offered later in the drawer. | e2e test. |
| FR-HOB-5 | Must | Confirming a hobby immediately enqueues an Interest Profiler job. Each loadout slot shows a status chip: Resolving, Ready, Thin sources or Not found. | e2e test with stubbed APIs. |
| FR-HOB-6 | Must | Versus pairs are chosen by active ranking: the pair whose current Bradley-Terry scores are closest, never repeating a pair. Ties go to the pair whose hobbies have had fewer comparisons so far. Results update preference weights; skipping leaves weights equal. | Unit test, including the tie-break. |
| FR-HOB-7 | Must | The preview never shows an unverified mapping. It waits at most 10 s for a verified one, then the Start button continues without it. | Test with a mapping forced to fail and one that takes longer than 10 s. |
| FR-HOB-8 | Must | Game feel without pressure: loadout bar, card-flip and slot-fill animations, CC0 sound cues muted by default, reduced motion respected, and no timers on any onboarding step. | Visual regression and axe. |
| FR-HOB-9 | Must | Median onboarding time at or under 90 s and a completion rate of at least 85%, measured from events. A 5-person usability test runs before M2 sign-off. | Funnel dashboard; test notes in docs. |
| FR-HOB-10 | Must | A nightly job pre-warms Hobby Schemas for all seed hobbies so popular picks are Ready at once. | Cache hit rate of at least 95% for seed picks. |
| FR-HOB-11 | Must | Every step is keyboard operable. | axe and keyboard e2e test. |

### 4.3 Interest Profiler

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-INT-1 | Must | Link hobby text to Wikidata items using the search API, then let the LLM pick among the top 5 candidates. Text that cannot be linked becomes a free-text L1 node with low confidence. | Top-1 accuracy of at least 85% on a 60-string golden set. |
| FR-INT-2 | Must | Build the L0 to L3 tree from Wikidata properties (instance of, subclass of, part of, genre, sport) and from MediaWiki category trees on Wikipedia or a matching Fandom wiki. | Tree depth of at least 2 for 90% of linked golden hobbies. |
| FR-INT-3 | Must | Extract a Hobby Schema per node into the `HobbySchema` JSON schema. Every element carries at least one citation (URL, passage hash and the exact source text cut from that passage, never the model’s version of the quote). Elements without a citation are discarded, and so is a near-verbatim match whose differing words include a negation or a number. | A citation test finds 100% of stored elements cited. |
| FR-INT-4 | Must | Hobby Schemas are cached globally by Wikidata ID and depth, and refreshed after 30 days. | Cache hit on the second learner with the same hobby. |
| FR-INT-5 | Must | Each profile hobby stores its L0–L3 node path, preference weight, status, source (onboarding, drawer or switcher) and timestamps. | Schema and unit tests. |
| FR-INT-6 | Must | Retrieved wiki text is treated as data. Extraction prompts tell the model to ignore instructions inside sources, and output must validate against the schema. | A prompt-injection fixture in a fake wiki page changes nothing. |
| FR-INT-7 | Should | A “that’s not right” control on any hobby fact lets the learner correct it. The correction is stored as a learner-specific schema patch and lowers that element’s global confidence. | e2e test. |
| FR-INT-8 | Must | Preference weights are Bradley-Terry scores fitted from pairwise choices: onboarding versus results (weight 1.0), drawer reordering (each adjacent swap counts as one choice, weight 1.0) and switcher overrides (weight 0.5). | Unit test on synthetic choices recovers the true ordering. |
| FR-INT-9 | Must | When a hobby has thin sources, the system falls back to a generic archetype schema (sport, story, music, game, craft, collection) and invites the learner to describe it in one line. | A niche-hobby fixture still produces a verified mapping or a plain fallback. |
| FR-INT-10 | Must | Profiler jobs run asynchronously on workers, with at most 2 LLM-backed jobs at a time. A hobby becomes usable by the selector as soon as its L1 schema is Ready; deeper levels fill in later. | Integration test. |

### 4.4 Best-Fit Hobby Selector

When a concept starts, the selector scores every Ready hobby in the profile, verifies the best candidates in order, and uses the first one that passes. The learner can override the choice at any time. How the score treats preference depends on the learner’s hobby choice mode (4.4.3); best fit is the default.

#### 4.4.1 Fit score

```latex
\mathrm{Fit}(h) = 0.35\,C_h + 0.30\,S_h + 0.20\,V_h + 0.15\,P_h
```

- **C** (essential coverage): essential relations of the concept mapped by hobby h, divided by all essential relations.
- **S** (normalized systematicity): the CP-SAT objective for h divided by the concept’s upper bound, the sum of weights of all its relations.
- **V** (verifier result): 1 if the mapping passed the full verifier, 0 if it failed, otherwise a prior equal to the historical pass rate for that hobby archetype and aim domain (0.5 when there is no history).
- **P** (preference): the hobby’s Bradley-Terry weight divided by the highest weight in the profile.
- The four weights live in configuration and are logged with every selection.
- This formula is **favourites mode**. In **best-fit mode** (the default, 4.4.3) P’s weight is 0 and the other three are renormalised to sum to 1:

```latex
\mathrm{Fit}_{\text{best}}(h) = \frac{0.35\,C_h + 0.30\,S_h + 0.20\,V_h}{0.85}
```

  With the starting weights that is 0.412 C + 0.353 S + 0.235 V. If M6 tunes the weights, best-fit mode renormalises the tuned C, S and V weights the same way.

#### 4.4.2 Selection procedure

1. **Cheap pass**: for each eligible hobby, reuse a cached mapping or run CP-SAT generate mode with a 250 ms limit, then compute C, S, V and P.
2. **Rank** by Fit for the learner’s mode (4.4.3). When two scores are within 0.03, prefer the hobby not used in the learner’s last two concepts, then the higher P. In best-fit mode this tie-break is the only place P counts.
3. **Verify in order**: run the full verifier on the top candidate. If it fails, set its V to 0, re-rank and verify the next, up to 3 full verifications.
4. **Fallback**: if no candidate passes, teach plain and say that none of the learner’s hobbies carries this concept cleanly.
5. **Cache** the result by concept key, profile hash and hobby choice mode.

#### 4.4.3 Hobby choice mode

A per-learner setting, “How we pick your hobby”, has two options:

- **Best fit for each topic** (default, also for guests): the selector picks the learner’s own eligible hobby (FR-SEL-2) that carries the concept best. Preference does not move the ranking; it only breaks ties within 0.03 (4.4.2 step 2).
- **My favourites first**: the 4.4.1 formula with the preference weight, as before.

Both modes choose only among the learner’s own hobbies, use the same eligibility, verification cascade and fallback, and offer “Try another hobby”. Changing the mode affects the next concept; the concept in progress keeps its hobby (FR-SEL-7). The switcher’s fit bands use the active mode’s Fit, so the list order and the bands agree.

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-SEL-1 | Must | On concept start, select one hobby automatically using 4.4.2. | Integration test on golden selection cases. |
| FR-SEL-2 | Must | Eligible hobbies are Ready, not removed, and have coverage C of at least 0.5. | Unit test. |
| FR-SEL-3 | Must | At most 3 full verifications per selection, then the plain fallback. | Unit test with forced failures. |
| FR-SEL-4 | Must | A subtle chip, “Using: {hobby} · Try another hobby”, appears in Teach, Build and Probe, with a reason label under it (FR-SEL-14). “Try another hobby” opens a switcher listing every other profile hobby with a fit band (Great at 0.75 or more, Good from 0.55, Stretch below 0.55) and an “Add a new hobby” field. | e2e test. |
| FR-SEL-5 | Must | An override runs the full verifier before anything is shown. If it fails, the learner sees which essential relation the hobby cannot carry and the next suggestion. The choice still counts as a preference signal (weight 0.5). | e2e test. |
| FR-SEL-6 | Must | A new hobby typed in the switcher starts a profiler job. When it is Ready, the switcher shows “New: {hobby} is ready”. The concept in progress never switches on its own. | e2e test. |
| FR-SEL-7 | Must | The selected hobby stays fixed for that concept’s loop unless the learner switches. Transfer and re-check items are always skin-off. | Policy test. |
| FR-SEL-8 | Must | The cheap pass finishes within 1.5 s at p95 for 5 Ready hobbies with cached schemas, not counting the final verification. | Benchmark. |
| FR-SEL-9 | Must | Every selection is logged with each candidate’s C, S, V, P and Fit, the weights used, the hobby choice mode, the winner, and whether it was automatic or an override. | Schema test. |
| FR-SEL-10 | Could | A learned re-ranker (logistic regression on selection and override logs) can replace the hand weights behind a flag, but only after it beats them on offline replay. | Replay report in MLflow. |
| FR-SEL-11 | Must | With no Ready hobby, the concept is taught plain and the chip reads “Your hobbies are still loading” with live status. | e2e test. |
| FR-SEL-12 | Must | A hobby choice mode setting, “How we pick your hobby”, offers “Best fit for each topic” (default) and “My favourites first” (4.4.3). It sits in the hobby drawer, is stored per user (`users.hobby_choice_mode`), defaults to best fit for guests and new accounts, and carries over in the guest-to-account merge (FR-ONB-3). | API test for storage and default; drawer e2e; merge test. |
| FR-SEL-13 | Must | Best-fit mode ranks the learner’s eligible hobbies by Fit with P’s weight set to 0 and C, S and V renormalised (4.4.1); P only breaks ties within 0.03. Favourites mode keeps the 4.4.1 formula unchanged. “Try another hobby” works in both modes, and an override is still recorded as a preference signal (weight 0.5, FR-SEL-5). | Unit tests: (1) best fit picks the highest-fit hobby even when it is the least preferred (A: C 0.8, S 0.7, V 1, P 1; B: C 0.9, S 0.8, V 1, P 0 → best fit picks B, favourites picks A); (2) favourites mode gives the same choices as before on the golden selection cases; (3) within 0.03, best fit breaks the tie by variety, then P; (4) an override in either mode writes a 0.5 pairwise choice. |
| FR-SEL-14 | Must | The lesson shows why its hobby was picked: “Picked: best fit for this topic” (best-fit mode), “Picked: one of your favourites that fits” (favourites mode) or “Picked by you” (after an override). | e2e test for each label. |

### 4.5 Hobby Profile Manager

An always-available drawer lets the learner add, deepen, reorder or remove hobbies mid-journey without leaving the current screen.

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-PROF-1 | Must | A “+ Add / Edit Hobbies” button in the header of every screen opens a drawer (a bottom sheet on mobile). | e2e test from each main screen. |
| FR-PROF-2 | Must | The drawer lists each hobby with its status chip and L0–L3 path. Actions: drag to reorder, Go deeper (L2 and L3 chips), Remove, and Add (the same picker as onboarding). | e2e test. |
| FR-PROF-3 | Must | A profile holds at most 10 hobbies. | API test. |
| FR-PROF-4 | Must | Adding a hobby enqueues a profiler job. `hobby_status` events on the SSE stream update the drawer and switcher live, and the hobby joins selection as soon as it is Ready. | Integration test. |
| FR-PROF-5 | Must | Removing a hobby excludes it from future selection at once. Past mappings and evidence stay in the report history unless the learner ticks “Also delete history for this hobby”. That option purges only the learner’s own data for the hobby: their builds and the transcripts of those builds, the user and co-built mappings they own, and evidence tagged with the hobby. Shared system mappings stay. | e2e test; a purge test confirms system mappings and other learners’ rows are untouched. |
| FR-PROF-6 | Must | Any profile change invalidates cached selections, because the selection cache key includes a profile hash and the hobby choice mode. The concept in progress keeps its hobby. | Unit test. |
| FR-PROF-7 | Should | Going deeper on a hobby re-scores it at the new depth the next time it is a candidate. | Integration test. |

## 5. Functional requirements: compiler, mapper, verifier and kernels

The engine turns any aim into a typed graph, aligns it with any hobby through a CP-SAT model, and refuses to show any mapping that fails verification against a truth kernel.

### 5.1 Aim Compiler

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-AIM-1 | Must | Ground the aim by retrieving passages from learner uploads (if any) and Wikipedia (search plus page extracts), then chunk, embed and store them with citations. Upload excerpts, and text derived from them, are sent only to the local model unless the learner has turned on "Use my uploaded notes with the online AI for better results" (off by default; NFR-PRIV-2, ADR-008). The upload UI shows a one-line notice about this. | Each compiled graph lists its sources. With the setting off, no LLM call after grounding goes to a hosted provider for an aim with uploads. |
| FR-AIM-2 | Must | Generate an Aim Graph that validates against the `AimGraph` schema, with 5 to 40 concept nodes. Each FailureMode links to at least one concept, and each concept has an OracleBinding (a kernel ID or `rubric`). | Schema validation in CI on 15 golden aims. |
| FR-AIM-3 | Must | Validate the graph: prereq edges form a DAG and every node is reachable. When uploads exist, at least 80% of their headings must match a node (cosine similarity of at least 0.6). | Validator unit tests with cyclic and incomplete fixtures. |
| FR-AIM-4 | Must | Self-consistency: generate 3 candidate graphs, cluster nodes by embedding (cosine of at least 0.85), and keep only nodes and edges that appear in at least 2 candidates. | Unit test on synthetic candidates. |
| FR-AIM-5 | Must | Cache compiled graphs by a canonical aim key (normalized text embedding with cosine of at least 0.92, and no uploads). | Cache hit test. |
| FR-AIM-6 | Must | Each concept stores its relations in canonical form (subject, relation, object, order) and marks its essential relations, which the mapper and the Understanding Report use. | Schema test. |
| FR-AIM-7 | Should | The learner can open the Aim Graph as a concept map and choose where to start. By default, the loop starts at the first concept whose prerequisites are understood. | e2e test. |

### 5.2 Structure Mapper

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-MAP-1 | Must | Represent the concept’s aim subgraph (the concept, its 1-hop neighbours and its FailureModes) and the selected Hobby Schema node as typed triples. | Unit test. |
| FR-MAP-2 | Must | Generate match hypotheses: the top-k hobby elements per aim element by embedding similarity of role descriptions, plus LLM proposals, capped at 150 hypotheses. | Cap enforced in tests. |
| FR-MAP-3 | Must | Build one CP-SAT model (see 5.2.1) used by both modes. | Model unit tests. |
| FR-MAP-4 | Must | Generate mode returns the best mapping, up to 3 alternatives (found with no-good cuts), a systematicity score and the essential relations left unmapped, which form the boundary card. | Golden mapping eval. |
| FR-MAP-5 | Must | Check mode grades a learner mapping (see 5.2.2) and returns an edge state for every learner correspondence plus a list of amber relations. | Unit tests with planted contradictions. |
| FR-MAP-6 | Must | A learner mapping that differs from the reference but passes the verifier is labelled novel. It is never marked wrong for being different. | Test with a hand-built valid alternative. |
| FR-MAP-7 | Must | Solver limits: 2 s wall time, 2 workers. p95 solve time at or under 300 ms for 150 hypotheses. | Benchmark in CI. |
| FR-MAP-8 | Must | Cache mappings by concept key, Hobby Schema ID and depth path. The Best-Fit Hobby Selector (FR-SEL) reuses these cached results. | Cache hit test. |

#### 5.2.1 CP-SAT model

- **Variables**: a Boolean x\[a,h\] for each match hypothesis (aim element a, hobby element h) and a Boolean y\[r\] for each candidate relation match r.
- **One-to-one**: for each aim element, the sum of its x values is at most 1; the same holds for each hobby element.
- **Parallel connectivity**: for a relation match r that pairs R(a1, a2) with R'(h1, h2), y\[r\] is at most x\[a1,h1\] and at most x\[a2,h2\].
- **Incompatibility**: when an aim relation R(a1, a2) meets a hobby relation between h1 and h2 that contradicts it (reversed direction, or a relation type marked incompatible in the compatibility table), add the hard clause NOT(x\[a1,h1\] AND x\[a2,h2\]).
- **Objective**: maximize the weighted sum of y\[r\] plus a small bonus for using hobby elements the learner cares about. Weights are higher for relations whose arguments are themselves relations, and for essential relations. CP-SAT needs integer coefficients, so weights are scaled by 1,000 and rounded.

```latex
\max \; \sum_{r} w_r \, y_r \; + \; \lambda \sum_{a,h} \mathrm{interest}(h) \, x_{a,h}
```

#### 5.2.2 Check mode

1. Add each learner correspondence as an assumption literal, creating its x variable if it was not already a hypothesis. If the model is infeasible because of one-to-one or incompatibility clauses, `SufficientAssumptionsForInfeasibility` returns a small conflicting set of learner correspondences. These are **red**.
2. Remove the red correspondences, fix the rest, and maximize the objective. The result is the best consistent extension of the learner’s analogy.
3. Run the verifier’s candidate-inference check on the learner’s mapping. Any correspondence involved in an inference the kernel proves false is also **red**.
4. Essential relations that the extension or the reference mapping can carry, but the learner did not state, are **amber**.
5. Remaining learner correspondences are **green**. Those that differ from the reference mapping are also marked **novel**.

### 5.3 Verifier

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-VER-1 | Must | Structural check: the solver’s hard constraints plus schema validation of every mapping. | Unit tests. |
| FR-VER-2 | Must | Round-trip test: generate 3 skinned questions. A separate model call with no access to the mapping answers them in hobby terms. The answers are mapped back and compared with the kernel. Kernel-backed concepts pass only at 3 out of 3. | Integration test with a stubbed model. |
| FR-VER-3 | Must | Candidate inferences: for each aim relation implied by hobby relations among mapped elements, project it back to the aim and evaluate it with the kernel or rubric. False inferences are recorded and become probe material. | Unit test with a known false inference. |
| FR-VER-4 | Must | Misconception probes: for each FailureMode, build an item where the misconception gives a different answer. Reasoning inside the skin must still produce the correct answer. | Golden FailureMode fixtures. |
| FR-VER-5 | Must | Gate: a system mapping that fails any check is never shown. The next alternative is tried, and after 3 failures the concept is taught plain (unskinned). | e2e test with a forced failure. |
| FR-VER-6 | Must | A verifier report is stored with every mapping and shown in the operator console. | Schema test. |
| FR-VER-7 | Must | Mutation suite: corrupt verified golden mappings by swapping two correspondences, inverting a relation or dropping an essential relation. The verifier must reject at least 95%. | Runs nightly in CI. |

### 5.4 Truth kernels

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-KER-1 | Must | Kernel interface: `solve(item)`, `check(item, answer)` returning a verdict and explanation, optional `trace(item)` returning events, and `generate(params)` returning a new item. | Contract tests per kernel. |
| FR-KER-2 | Must | `code` kernel: runs Python reference implementations of algorithms and data structures in an nsjail sandbox (no network, read-only filesystem, 1 CPU-second, 256 MB, 2 s wall time) and emits trace events. | Sandbox escape and limit tests. |
| FR-KER-3 | Must | `math` kernel: SymPy and exact rational arithmetic for algebra, calculus, probability, statistics and linear algebra. | Property tests. |
| FR-KER-4 | Should | v1.1 kernels: `units` (pint), `logic` (truth tables), `chem` (RDKit), `grammar` (LanguageTool). | Per-kernel contract tests. |
| FR-KER-5 | Must | Rubric fallback for concepts with no kernel: an LLM judge with a rubric derived from the Aim Graph and required citations. Results are labelled “judged, not proven” and count for less in the Understanding Score. | Label visible in the report. |
| FR-KER-6 | Must | Reference implementations for code concepts are generated once per concept, then checked with property tests and against a second, independently generated implementation on at least 5 cases. Any disagreement blocks the kernel. | Differential test in CI. |

## 6. Functional requirements: learning loop, teach-back and mechanics

Each concept runs one loop: Teach, Build, Probe, Transfer. Only a passed Transfer check counts as understanding.

*Diagram: Only the skin-off Transfer check marks a concept as understood (Per-concept learning loop · five stages, two failure paths)*

A failed probe sends the learner to a short micro-teach of the broken relation. A failed Transfer after passed probes means the analogy did not carry over, so the system swaps to another mapping or teaches plain.

### 6.1 Loop policy

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-LOOP-1 | Must | Each concept has a stage: NEW, TEACH, BUILD, PROBE, TRANSFER, UNDERSTOOD or RETAINED. Every transition is logged as an event. | State machine unit tests. |
| FR-LOOP-2 | Must | When prior mastery is at least 0.8, offer “Prove it”, which skips to Transfer. Passing it marks the concept UNDERSTOOD. | e2e test. |
| FR-LOOP-3 | Must | TEACH shows the verified system mapping for the hobby chosen by the Best-Fit Hobby Selector (FR-SEL-1) in at least one interactive component with at least 2 embedded prediction checks. Readiness is the mean of prediction correctness and interaction depth. Hand over to BUILD when readiness reaches 0.7 or the learner presses “Let me try”. | Unit test on readiness; e2e handover. |
| FR-LOOP-4 | Must | BUILD uses the ladder in 6.1.1. Starting level = clamp(round(5 × mastery), 1, 5). Two certified builds in a row raise the level by 1; two failed builds lower it by 1. No bandit or learned policy changes the level. | Policy unit tests. |
| FR-LOOP-5 | Must | A build is certified when it has no red edges, at least 80% of essential relations are green or novel, and the verifier passes on the learner’s mapping. | Unit test. |
| FR-LOOP-6 | Must | PROBE runs 2 to 5 probes. Sources in priority order: false candidate inferences from the learner’s mapping, amber relations, then misconception probes. Answers are given in hobby terms and checked by the kernel through the mapping. | Integration test. |
| FR-LOOP-7 | Must | A failed probe triggers a micro-teach of only the relation involved (one component, at most 60 s), then a fresh probe on the same relation. | e2e test. |
| FR-LOOP-8 | Must | TRANSFER runs 3 to 5 skin-off items in the aim’s real notation, generated by the kernel where possible, on a different surface from earlier items. Passing needs at least 80% correct. | Item generator tests. |
| FR-LOOP-9 | Must | If probes pass but Transfer fails, flag “analogy-only understanding” and re-teach that relation with the selector’s next-best hobby, an alternative mapping, or plainly. | e2e test. |
| FR-LOOP-10 | Must | Low-energy mode: when session energy is below 0.4, shorten the loop to L1, one probe and two transfer items. Session energy = 0.4 × accuracy on the last 5 items + 0.3 × min(1, interactions per minute ÷ the learner’s median) + 0.3 × freshness, where freshness is 1 for the first 40 minutes of a session and falls linearly to 0 at 80 minutes. Until a learner has completed 3 sessions, a population default replaces their median (ADR-004). An “I’m tired” button sets it to 0. | Policy test, including a new learner on the population default. |
| FR-LOOP-11 | Must | After UNDERSTOOD, FSRS schedules a re-check. Passing a re-check at least 3 days later marks the concept RETAINED. | Scheduler test. |
| FR-LOOP-12 | Must | The learner can always pause, skip to Transfer or switch to plain (unskinned) mode. | e2e test. |

#### 6.1.1 Build ladder

| Level | The learner… | Solver call |
| --- | --- | --- |
| L1 Tweak | fills one blanked correspondence in the system mapping | Check mode with one assumption |
| L2 Repair | finds and fixes one deliberately wrong correspondence | Check mode; the planted error is a known red edge |
| L3 Extend | maps a relation the system left out | Check mode plus extension diff |
| L4 Build | builds the analogy from a blank graph or a free explanation | Full check mode |
| L5 Defend | survives a chain of probes against their own mapping | Inference, kernel, then probe, repeated |

### 6.2 Teach-back input modes

Text, voice and graph editing are three equal ways to give the same input. All three end in the same set of correspondences and are scored identically.

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-TB-1 | Must | Every Build and Speed-Teach task offers Text and Voice tabs, plus a Graph editor for L1 to L4. The learner’s last choice becomes the default, and switching mid-task keeps their work. | e2e test switches modes mid-task. |
| FR-TB-2 | Must | Text input allows up to 2,000 characters. Extraction runs live after an 800 ms pause and lights edges as relations are recognised. A Submit button triggers final grading. | Latency target in section 11. |
| FR-TB-3 | Must | Voice input supports push-to-talk and tap-to-toggle, up to 120 s per recording. Speech is transcribed in the browser with Whisper (transformers.js, tiny.en or base.en) on WebGPU, falling back to WebAssembly. If the browser cannot do either fast enough, a server fallback (faster-whisper) is used. | Browser matrix test. |
| FR-TB-4 | Must | The transcript is shown and editable before submit, so speech errors can be fixed. | e2e test. |
| FR-TB-5 | Must | Microphone permission is requested only when the learner first chooses Voice. If it is denied, the Text tab opens with no penalty. | e2e test with denied permission. |
| FR-TB-6 | Must | Audio is never stored by default. The server fallback deletes audio within 60 s of transcription. Transcripts are stored like typed text. | Storage audit test. |
| FR-TB-7 | Must | Graph editor: drag from an aim node to a hobby node to create a correspondence. A keyboard alternative lets the learner pick pairs from two lists. | Accessibility test. |
| FR-TB-8 | Must | The extractor turns text or a transcript into correspondences with span references to the learner’s words, so feedback highlights the exact phrase. | Extractor eval in section 12. |
| FR-TB-9 | Must | Grading depends only on the final text. The same text submitted as typed input and as an edited transcript gives identical edge states. | Parity test. |
| FR-TB-10 | Should | Voice delivery stats (pace, filler words) can be shown as optional information but never affect the Understanding Score. | Unit test on score inputs. |

### 6.3 Engagement mechanics

All five mechanics are solo. They reuse engine outputs, and none shows or compares any other learner’s data.

| ID | Priority | Mechanic | What the learner does | Engine output used | Counts as evidence |
| --- | --- | --- | --- | --- | --- |
| FR-MECH-1 | Must | Speed-Teach | Explains a concept to a hobby character within a time limit (60 s voice, 90 s text). Edges light as relations are recognised, then one follow-up question targets the biggest amber gap. | Extractor and check mode | Yes, as Build evidence |
| FR-MECH-2 | Should | Break the Analogy | Builds a scenario where the hobby version predicts the wrong result. The kernel adjudicates, and valid new breaks are added to the learner’s boundary card. | Candidate inferences and kernel | Yes, as deep evidence |
| FR-MECH-3 | Should | Probe Combo | Answers a timed chain of probes with a combo multiplier. A miss costs a 20 s micro-teach, then the run continues. IRT keeps success near 70%. | Probe generator and IRT | Yes, as Probe evidence |
| FR-MECH-4 | Should | Pair-Map | Takes turns with the AI placing edges. The AI leaves the keystone relation to the learner and plants one wrong edge to catch. | Live check mode | Yes, as Build evidence |
| FR-MECH-5 | Should | Analogy Evolution | Replays their own analogy’s versions as the systematicity score rises, and keeps certified analogies in a personal collection exportable as PNG. | Mapping versions | No, display only |

#### 6.3.1 Speed-Teach scoring

- **Coverage** = essential relations that are green or novel, divided by all essential relations.
- **Precision** = 1 minus red correspondences divided by all stated correspondences.
- **Score** = 100 × coverage × precision. The time limit is only the format; time never enters the score.
- The result screen lists missed relations, highlights the learner’s own phrases for red edges, and shows the personal best for that concept.

#### 6.3.2 Rules for all mechanics

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-MECH-6 | Must | No API response or screen contains another learner’s data, rank or name. | Contract test over all endpoints. |
| FR-MECH-7 | Must | Streaks include 2 freeze days per week. There are no loss-framed notifications, and a break prompt appears after 25 minutes of continuous timed rounds. | Policy tests. |

## 7. Understanding Report and scoring

For every concept, the learner sees one score with an uncertainty band, a level, and the evidence behind both. Transfer evidence carries the most weight, and only a passed Transfer check can reach “Can apply”.

### 7.1 Evidence model

Each evidence event e has an outcome s (1 for success, 0 for failure, or a fraction for partial credit), a weight w set by its type, and a decay factor d that shrinks older evidence. The score is the mean of a Beta posterior:

```latex
\alpha = 1 + \sum_e w_e \, s_e \, d_e, \qquad \beta = 1 + \sum_e w_e \, (1 - s_e) \, d_e, \qquad U = \frac{\alpha}{\alpha + \beta}
```

```latex
d_e = 0.5^{\,(t_{now} - t_e) / h}, \qquad h = \text{half-life derived from the concept's FSRS stability}
```

Until a concept has an FSRS stability for the learner (it gets one at its first FSRS review), h is a fixed starting half-life of 7 days (ADR-004).

The report shows U with its 90% credible interval from Beta(α, β), so a score built on little evidence shows a wide band.

| Evidence type | Weight | Notes |
| --- | --- | --- |
| Transfer item (kernel-checked) | 3.0 | The only evidence that can unlock “Can apply”. |
| Spaced re-check item (kernel-checked) | 3.0 | Required for “Retained”. |
| Probe answer (kernel-checked through the mapping) | 1.5 |  |
| Valid analogy break (Break the Analogy) | 1.5 | Only kernel-confirmed breaks count. |
| Essential relation in a build or Speed-Teach | 0.5 each | Green or novel counts as success; red counts as failure. |
| In-widget prediction during Teach | 0.25 |  |
| Any rubric-judged item (no kernel) | Half its type’s weight | Labelled “judged, not proven”. |

### 7.2 Levels

| Level | Condition |
| --- | --- |
| Not yet | None of the conditions below is met. |
| Intuition | At least 2 correct in-widget predictions during Teach. |
| Can explain | A certified build or a Speed-Teach result with coverage of at least 0.8 and no red edges. |
| Can apply | Transfer passed with at least 80% correct. |
| Retained | A spaced re-check passed at least 3 days after reaching “Can apply”. |

The score can fall through decay or new failures. A failed re-check moves a concept from “Retained” back to “Can apply” and schedules an earlier re-check.

### 7.3 Report requirements

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-UND-1 | Must | Each concept report shows the score, its 90% interval, the level and the date of the last evidence. | Formula unit tests against hand-computed fixtures. |
| FR-UND-2 | Must | A relation breakdown lists each essential relation as solid, shaky or missing, based on build, probe and transfer history. Shaky relations quote the learner’s own phrases. | e2e test. |
| FR-UND-3 | Must | A misconceptions panel lists FailureModes that were triggered, resolved or are still open. | e2e test. |
| FR-UND-4 | Must | The report flags “analogy-only” when probe success is above 0.8 and transfer success is below 0.6. | Unit test. |
| FR-UND-5 | Must | A retention forecast shows the FSRS probability of recall in 7 days and the next re-check date. | Unit test against py-fsrs. |
| FR-UND-6 | Must | The report gives exactly one recommended next action, such as “Re-check normalization in 2 days” or “Try an L4 build”. | Rule tests. |
| FR-UND-7 | Must | An aim-level view shows the concept map coloured by level. The aim score is the mean of concept scores weighted by graph centrality, and it is never shown without the map. | e2e test. |
| FR-UND-8 | Should | Before Transfer, the learner rates their confidence (“How sure are you?”). The report compares confidence with results so the learner can see their own calibration. | e2e test. |
| FR-UND-9 | Must | The operator dashboard plots predicted score against next-transfer correctness (a reliability diagram). The target is an expected calibration error at or under 0.1 after 500 transfer events (simulated plus real). | Metric computed nightly. |
| FR-UND-10 | Must | The learner can open every evidence item behind the score: what was asked, what they answered and how it was checked. | e2e test. |

## 8. Generative UI

Backend agents emit declarative A2UI messages that reference only a fixed catalog of learning components, so the browser never runs generated code. [A2UI](https://github.com/a2ui-project/a2ui) is an Apache-2.0 declarative JSON format for agent-generated UI with a registry for mapping types to custom client components.

### 8.1 Requirements

| ID | Priority | Requirement | Acceptance |
| --- | --- | --- | --- |
| FR-UI-1 | Must | Messages follow the A2UI v1.0 specification (agent-to-renderer messages `createSurface`, `updateComponents`, `updateDataModel` and `deleteSurface`), delivered as AG-UI events over the session’s SSE stream. Hobby theme tokens are applied by the app, not sent in `createSurface` (v1.0 has no `theme`). The protocol version is pinned in the schemas package. | Contract tests on recorded streams. |
| FR-UI-2 | Must | The renderer is the official A2UI React renderer (`@a2ui/react` with `@a2ui/web_core`, exact versions pinned) with SyncBud’s custom catalog, behind an adapter layer so it can be replaced by an in-house interpreter if needed. The decision is recorded in ADR-001. | ADR present; renderer tests pass. |
| FR-UI-3 | Must | Each component’s props have a JSON Schema in the schemas package. Specs are validated by Pydantic before sending and by zod before rendering. An invalid spec is logged and replaced with a generic fallback card; it never crashes the page. | Fuzz test (FR-UI-8). |
| FR-UI-4 | Must | Components that compute (ParamSim, PredictionCheck, IconArray) call kernel endpoints. The client never computes a truth itself. | Code review checklist plus a lint rule banning math libraries in those components. |
| FR-UI-5 | Must | Hobby theme tokens: a palette checked for contrast of at least 4.5:1, icons from bundled sets (game-icons.net CC-BY 3.0, OpenMoji CC-BY-SA 4.0, Lucide ISC), CC0 sound cues muted by default, and a vocabulary map taken from the mapping. Tokens never change layout or behaviour. An attributions page lists all icon and sound sources. | Contrast unit test; attribution page e2e. |
| FR-UI-6 | Must | All spec text is rendered as plain text: React escaping, never raw HTML, so characters such as `<`, `>` and `->` are allowed and shown literally (maths and code need them). External URLs are forbidden by schema rules on specific fields (component text props and short names/labels). Code and formulas live in their own components (CodeBlock, MathBlock); MathBlock's KaTeX output is the only HTML sink, with `trust: false`. Images come only from bundled icon sets. | Schema tests: URLs rejected on those fields; maths and code text accepted. Lint forbids raw-HTML sinks except the reviewed KaTeX one. Malicious specs render as literal text. |
| FR-UI-7 | Must | Text budget: any single text block in a spec is at most 280 characters. Longer explanations are split across interaction steps. | Schema maxLength. |
| FR-UI-8 | Must | fast-check generates random valid specs for every component, and the renderer never throws. Playwright runs visual regression on golden specs. | CI jobs. |
| FR-UI-9 | Must | Every component is keyboard operable, has ARIA labels, respects reduced motion and captions its audio cues. | axe-core in Playwright, zero serious violations. |

### 8.2 Component catalog v1

| Component | Purpose | Data source |
| --- | --- | --- |
| ConceptGraph | View and edit an aim-to-hobby mapping with edge states | Mapping and check-mode results |
| TraceStepper | Step through a kernel trace (arrays, pointers, recursion) | Code kernel trace events |
| StateTable | Tables that fill cell by cell, such as DP tables | Code kernel trace events |
| TreeBracket | Trees drawn as brackets or hierarchies | Trace or Aim Graph |
| NodeLinkGraph | Graphs and traversals | Code kernel trace events |
| IconArray | Natural-frequency grids for probability | Math kernel |
| ParamSim | Sliders that drive kernel-computed outputs and plots | Kernel endpoint |
| Timeline | Ordered events or sequences | Spec |
| ScenarioCard | A probe or scenario with options or a free answer | Probe item |
| PredictionCheck | Inline “what happens next?” question | Item and kernel |
| TeachBackInput | Text and Voice tabs with live edge lighting and an editable transcript | Extractor stream |
| Flashcard | Quick recall | FSRS item |
| TimerCombo | Timed rounds and combo meter | Round state |
| BoundaryCard | Where the analogy stops | Mapping |
| ReportPanel | Understanding Report for a concept or an aim | Learner model |
| EvolutionReplay | Morphing replay of analogy versions | Mapping versions |
| MathBlock | KaTeX-rendered formula | Spec text |
| CodeBlock | Monospace code shown as plain text (no execution, no HTML) | Spec text |

### 8.3 Hand-written screens

Some screens are ordinary React code, not generated: the five-step onboarding (4.2), the “+ Add / Edit Hobbies” drawer (4.5), the “Using: {hobby} · Try another hobby” chip, its reason label and the switcher (4.4), the Home screen (aims, hobbies, concept map), the settings page (input mode, sound, data export and deletion) and the operator console. They share the theme tokens with the catalog components.

## 9. Data model

PostgreSQL 16 with pgvector holds all state. Graphs are stored as JSONB documents and analysed in Python with NetworkX, so no graph-database extension is needed. Graphs here hold tens to a few hundred nodes, so in-memory analysis is fast.

### 9.1 Tables

| Table | Key fields | Notes |
| --- | --- | --- |
| users | id, kind (guest or oauth), oauth\_provider, oauth\_sub, onboarding\_completed\_at, hobby\_choice\_mode (best\_fit or favourites, default best\_fit), created\_at, last\_seen\_at | Guests are purged after 30 days without activity. |
| aims | id, user\_id, text, type\_mix, canonical\_key, aim\_graph\_id, status |  |
| aim\_graphs | id, canonical\_key, version, graph (JSONB), validation (JSONB), sources (JSONB) | Shared cache across learners. |
| concepts | id, aim\_graph\_id, key, name, relations (JSONB), essential\_relations, oracle\_binding |  |
| documents | id, user\_id, aim\_id, filename, sha256, created\_at | Learner uploads. |
| chunks | id, corpus (aim, hobby or user), source\_id, text, embedding vector(384), tsv tsvector, citation (JSONB) | HNSW index on embedding; GIN index on tsv. |
| hobby\_nodes | id, wikidata\_qid, label, description, depth, parent\_id, source\_urls | Global. |
| hobby\_schemas | id, hobby\_node\_id, version, schema (JSONB), fetched\_at | Global cache, refreshed after 30 days. |
| hobby\_seeds | category, hobby\_node\_id, rank | Curated onboarding suggestions; schemas pre-warmed nightly. |
| schema\_patches | id, user\_id, hobby\_schema\_id, patch (JSONB) | Learner corrections (FR-INT-7). |
| user\_hobbies | id, user\_id, label, node\_path (L0–L3 node IDs), weight, status, source (onboarding, drawer or switcher), removed\_at, created\_at, updated\_at | The hobby profile; at most 10 active rows per learner. |
| pairwise\_choices | id, user\_id, winner\_hobby\_id, loser\_hobby\_id, source (versus, reorder or override), weight, created\_at | Input to Bradley-Terry weights. |
| onboarding\_runs | id, user\_id, step\_timings (JSONB), skipped\_steps, completed\_at | Funnel analysis. |
| hobby\_selections | id, user\_id, concept\_id, profile\_hash, mode (best\_fit or favourites), weights (JSONB), candidates (JSONB with C, S, V, P, Fit), chosen\_hobby\_id, kind (auto or override), verifications\_run, created\_at | Selector log and re-ranker training data. |
| mappings | id, concept\_id, hobby\_schema\_id, provenance, user\_id, correspondences (JSONB), relation\_matches (JSONB), systematicity, verifier\_report (JSONB), parent\_mapping\_id, created\_at | Versions chain through parent\_mapping\_id. user\_id is null for system mappings and set for user and co-built mappings. |
| learner\_builds | id, user\_id, concept\_id, mapping\_id, ladder\_level, mode (text, voice or graph), transcript\_id, edge\_states (JSONB), certified, created\_at |  |
| transcripts | id, user\_id, text, source (typed or speech), created\_at | Audio is never stored. |
| items | id, concept\_id, kind (teach\_check, probe, transfer or recheck), skinned, spec (JSONB), answer (JSONB), kernel, irt\_a, irt\_b |  |
| evidence | id, user\_id, concept\_id, type, outcome, weight, item\_id, hobby\_id, created\_at | Input to the Understanding Score. |
| concept\_state | user\_id, concept\_id, stage, ladder\_level, selected\_hobby\_id, alpha, beta, level, fsrs\_stability, fsrs\_difficulty, next\_review\_at | One row per learner and concept. |
| events | id, user\_id, session\_id, name, props (JSONB), ts | Partitioned by month; raw rows kept 180 days. |
| experiments | key, variant, user\_id | Deterministic hash assignment. |

### 9.2 Shared schemas

The schemas package owns JSON Schema (2020-12) definitions for AimGraph, HobbySchema, HobbyProfile, PairwiseChoice, HobbySelection, OnboardingState, Mapping, LearnerState, EvidenceEvent, every catalog component’s props and every API payload. TypeScript types and Pydantic models are generated from them, and a CI check fails if the generated code is out of date.

### 9.3 Data rights

- Export: `GET /v1/me/export` returns all of a learner’s rows as JSON within 1 minute.
- Deletion: `DELETE /v1/me` removes all of a learner’s rows, including the user and co-built mappings they own. Shared caches (aim graphs, hobby schemas, system mappings) hold no personal data and stay.
- Per-hobby purge: “Also delete history for this hobby” (FR-PROF-5) removes only the learner’s builds and their transcripts, owned user and co-built mappings, and evidence tagged with that hobby.
- Backups age out after 14 days, so deleted data leaves backups within that window.

## 10. External interfaces

The browser sends commands to one FastAPI service over REST and receives all UI updates on one SSE stream per session. Every payload is defined in the schemas package.

### 10.1 Public HTTP API (v1)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | /v1/sessions | Create a guest session and return a signed guest token. |
| POST | /v1/auth/{provider}/start, /v1/auth/{provider}/callback | GitHub or Google OAuth upgrade and guest merge. |
| POST | /v1/stream-tickets | Issue a short-lived ticket (60 s) for opening the SSE stream. |
| GET | /v1/stream?ticket= | SSE stream of AG-UI events carrying A2UI messages, plus `hobby_status` events. |
| GET | /v1/onboarding/categories | Category cards with their seed suggestion chips. |
| POST | /v1/onboarding/progress | Record step timings and skips; mark onboarding complete. |
| GET | /v1/hobbies/search?q=&category= | Typeahead over seeds and Wikidata (label plus short description). |
| GET | /v1/hobbies/{node\_id}/children | L2 or L3 chips for a hobby node. |
| GET | /v1/me/hobbies | The learner’s hobby profile with statuses and weights. |
| POST | /v1/me/hobbies | Add a hobby (node ID or free text); enqueues profiling. |
| PATCH | /v1/me/hobbies/{id} | Go deeper (new L2 or L3 node) or rename. |
| DELETE | /v1/me/hobbies/{id}?purge\_history= | Remove a hobby, optionally with its history. |
| POST | /v1/me/hobbies/pairwise | Record versus results or a reorder as pairwise choices. |
| POST | /v1/uploads | Upload notes (PDF, TXT or MD, up to 10 MB). |
| POST | /v1/aims | Create an aim (text plus optional upload IDs) and start compiling. |
| GET | /v1/aims/{id}/map | Concept map with levels. |
| POST | /v1/concepts/{id}/start | Start or resume the loop; runs the Best-Fit Hobby Selector when no hobby is set. |
| GET | /v1/concepts/{id}/hobby-fit | The selected hobby and every other profile hobby with its fit band. |
| POST | /v1/concepts/{id}/hobby | Override the hobby for this concept (verified before use). |
| POST | /v1/actions | Learner action from a component: answer, edge edit, slider change, skip, pause, switch to plain mode. |
| POST | /v1/teachback | Submit typed text or an edited transcript for extraction and grading. |
| POST | /v1/asr | Server speech fallback (audio up to 120 s). Returns a transcript and deletes the audio. |
| GET | /v1/concepts/{id}/report | Understanding Report for a concept. |
| GET, PATCH | /v1/me/settings | Learner settings, including the hobby choice mode (FR-SEL-12). |
| GET | /v1/me/export | Export all learner data. |
| DELETE | /v1/me | Delete all learner data. |
| GET | /healthz, /readyz, /metrics | Health checks and Prometheus metrics. |

Operator endpoints live under /admin and require an operator token. They cover eval runs, golden-set management, cache stats, feature flags and kill switches.

### 10.2 Internal interfaces

- **Kernel runner**: cluster-internal HTTP, `POST /run` with kernel, operation and payload. It is not reachable from outside the cluster.
- **Model router**: OpenAI-compatible chat calls through the LiteLLM SDK to Ollama and optional hosted providers. Every structured call passes a JSON Schema, validates the reply with Pydantic and retries once with a repair prompt.
- **Workers**: ARQ jobs on Redis for compilation, ingestion, schema extraction, speech fallback and hobby profiling and seed pre-warming, and nightly jobs (IRT fitting, Bradley-Terry refits, FSRS reviews, dbt runs, backups).

### 10.3 External services

| Service | Used for | Handling |
| --- | --- | --- |
| Wikidata API | Entity linking and properties | 30-day cache, descriptive User-Agent, exponential backoff |
| MediaWiki API (Wikipedia, Fandom) | Category trees and page extracts | Cache; attribution stored with every passage |
| Hosted LLM free tiers (optional) | Long or high-quality generation | Router falls back to the local model on error or quota |
| GitHub and Google OAuth | Sign-in | Standard OAuth 2.0 with PKCE |
| GitHub Actions and GHCR | CI and container images | Public repository free tier |
| Vercel | Frontend hosting | Hobby plan |

## 11. Non-functional requirements

The system must feel instant on cached paths, stay usable with only the local model, and fit within 10 GB of RAM on one free VM. Production has no GPU, so every latency target is measured on CPU-only runs; a GPU may speed up local development but never counts towards a target (ADR-005).

| ID | Category | Requirement | Verified by |
| --- | --- | --- | --- |
| NFR-PERF-1 | Performance | First visible compile progress within 2 s at p95. | Playwright timing |
| NFR-PERF-2 | Performance | First interactive Teach widget within 3 s at p95 when the aim graph and mapping are cached. When uncached on the local model only, progress is streamed throughout; the p95 target for this path is measured in M1 and set by an ADR, replacing the earlier 25 s guess. | Playwright timing; M1 measurement report |
| NFR-PERF-3 | Performance | Check-mode grading within 500 ms server time at p95 for up to 150 hypotheses (solver alone within 300 ms). | pytest-benchmark |
| NFR-PERF-4 | Performance | Live text extraction updates within 1.5 s of a typing pause at p95. | Load test |
| NFR-PERF-5 | Performance | In-browser transcription of 30 s of speech within 10 s on a laptop with WebGPU; server fallback within 20 s. | Manual benchmark recorded in docs |
| NFR-SCAL-1 | Scalability | 25 concurrent active learners on the single VM while meeting the latency targets above. | k6 load test |
| NFR-REL-1 | Reliability | A hosted LLM failure never blocks the loop: the router falls back to the local model within 10 s. | Fault-injection test |
| NFR-REL-2 | Reliability | Nightly pg\_dump to OCI Object Storage, kept 14 days. Recovery time at or under 60 minutes; data loss at or under 24 hours. | Monthly restore drill |
| NFR-SEC-1 | Security | Follow OWASP ASVS Level 1. No secrets in the repository (gitleaks in CI). Secrets are stored as Kubernetes secrets. | CI checks |
| NFR-SEC-2 | Security | The kernel sandbox has no network, a read-only filesystem, seccomp, and CPU, memory and time limits. | Escape tests |
| NFR-SEC-3 | Security | Prompt-injection defence: retrieved text and learner text are wrapped as data, outputs must validate against schemas, and agents have no tools beyond retrieval, solver and kernels. | Injection fixtures |
| NFR-SEC-4 | Security | Rate limits per guest token and per IP: 60 LLM-backed calls per hour, 20 new aims per day and 20 hobby additions per day. | API tests |
| NFR-PRIV-1 | Privacy | No third-party analytics or trackers. Audio is never persisted (server fallback deletes it within 60 s). Export and deletion complete within 1 minute. | Audit tests |
| NFR-PRIV-2 | Privacy | Hosted LLMs receive only the aim text and public passages (Wikipedia) by default. Excerpts of uploaded notes go to a hosted provider only with the learner's opt-in, set per learner, off by default and changeable at any time. Hosted providers run with zero data retention enabled where offered (ADR-008). | Compiler routing tests, API tests |
| NFR-ACC-1 | Accessibility | WCAG 2.2 AA. Voice is always optional, and every mechanic can be completed by keyboard and text alone. | axe-core, manual keyboard pass |
| NFR-COST-1 | Cost | $0 per month. A usage panel counts calls per hosted provider and cuts a provider off at 80% of its known free limit. | Operator console |
| NFR-RES-1 | Resources | Steady-state memory of all pods at or under 10 GB on the VM, using the limits in section 13.4. | Grafana memory panel |
| NFR-MAINT-1 | Maintainability | Line coverage of at least 80% for the core Python packages (mapper, verifier, learner model, loop policy) and at least 70% for the web app. mypy strict on core packages and TypeScript strict mode everywhere. | CI coverage gates |
| NFR-MAINT-2 | Maintainability | Architecture decisions recorded as ADRs in docs/adr. Conventional commits. Every prompt is versioned in the repository with tests. | Review |
| NFR-PORT-1 | Portability | Images build for linux/arm64 and linux/amd64. `make up` runs the whole stack with Docker Compose on a 16 GB laptop. | CI matrix |
| NFR-OBS-1 | Observability | Every request and agent step is traced with OpenTelemetry. LLM calls are traced in MLflow. Logs are structured JSON shipped to Loki. | Dashboard review |

### 11.1 Onboarding and hobby selection

| ID | Category | Requirement | Verified by |
| --- | --- | --- | --- |
| NFR-PERF-6 | Performance | Hobby typeahead returns within 400 ms at p95 from cache and within 1.2 s at p95 when Wikidata is queried. | Load test |
| NFR-PERF-7 | Performance | Seed hobbies are Ready on pick (cache hit rate of at least 95%). Other hobbies reach Ready within 30 s at p95 with a hosted model, or 60 s on the local model only. | Integration timing |
| NFR-PERF-8 | Performance | The selector’s cheap pass finishes within 1.5 s at p95 for 5 Ready hobbies, not counting the final verification. | pytest-benchmark |
| NFR-UX-1 | Usability | Median onboarding time at or under 90 s; onboarding completion of at least 85%; first visit to first interactive component within 2 minutes at p75. | Funnel dashboard |
| NFR-UX-2 | Usability | Override rate (overrides divided by automatic selections) at or under 25% after 200 selections. A higher rate triggers a review of fit weights. | Grafana panel |

## 12. ML and AI requirements

Ten learned, scored or LLM-driven components ship in v1. Each has an offline metric with a release threshold and a live monitor, and no LLM decides correctness where a kernel exists.

### 12.1 Components and thresholds

| Component | v1 approach | Offline metric and release threshold | Live monitor |
| --- | --- | --- | --- |
| Aim-type classifier | Zero-shot LLM; distilled MiniLM classifier later | Accuracy of at least 85% on 40 golden aims | Label distribution drift |
| Aim Graph compiler | LLM with self-consistency (FR-AIM-4) | At least 90% of human-approved essential concepts present on 15 golden aims; zero cycles | Validation failure rate |
| Entity linker | Wikidata search plus LLM reranking | Top-1 accuracy of at least 85% on 60 hobby strings | Unlinked rate |
| Structure mapper | CP-SAT with LLM hypotheses | At least 80% of mappings rated acceptable by the operator on 30 golden pairs | Verifier rejection rate |
| Verifier | Round-trip, kernels and probes | Mutation catch rate of at least 95%; false rejection of approved mappings at or under 10% | Gate pass rate |
| Best-Fit Hobby Selector | Hand-weighted fit score plus verification cascade (4.4) | Picks an operator-approved hobby in at least 80% of 40 golden selection cases | Override rate (NFR-UX-2) |
| Selector re-ranker (Could) | Logistic regression on selection and override logs | Beats the hand weights on offline replay (top-1 agreement with the hobby finally used) | Override rate by variant |
| Teach-back extractor | LLM with constrained JSON and spans | Correspondence F1 of at least 0.8 on 100 labelled explanations | Rate of learner edits after grading |
| Learner model | Beta evidence model plus FSRS | Expected calibration error at or under 0.1 after 500 transfer events | Reliability diagram |
| Item difficulty | 2PL IRT fitted nightly | Item fit statistics within bounds | Misfit item count |

### 12.2 Models and serving

- **Local LLM**: a 3–4B instruct model, 4-bit quantized, served by Ollama on the VM. The specific model is chosen by running the golden sets on 2 or 3 candidates (for example from the Qwen and Llama families), and the choice is recorded in an ADR.
- **Hosted LLMs**: optional free tiers behind the router, used for compilation and schema extraction when available. Results are cached so each aim and hobby is processed once. Uploaded notes stay with the local model unless the learner opts in (NFR-PRIV-2).
- **Embeddings**: bge-small-en-v1.5 (384 dimensions) through fastembed on ONNX Runtime, CPU only.
- **Reranker**: the ms-marco-MiniLM-L-6-v2 cross-encoder (Apache-2.0, about 80 MB as ONNX) through fastembed, loaded only in the worker pods (ADR-003).
- **Speech**: Whisper tiny.en or base.en in the browser through transformers.js; faster-whisper base.en (int8) as the server fallback.

### 12.3 Golden sets and the eval harness

- **Golden aims**: 15 aims across at least 8 domains, with human-approved essential concepts and FailureModes.
- **Golden pairs**: 30 aim and hobby pairs covering at least 10 domains and 15 hobbies, including hard cases: niche hobbies, ambiguous hobby names and hobbies with thin sources.
- **Golden selection cases**: 40 cases, each a concept plus a 3–5 hobby profile, with the operator-approved acceptable winners.
- **Labelled explanations**: 100 learner-style explanations (typed and transcribed) with gold correspondences, including deliberately wrong ones.
- **Seed hobbies**: at least 30 per onboarding category with verified Wikidata IDs.
- **Mutation suite**: generated automatically from verified golden mappings (FR-VER-7).
- `make eval` runs everything and logs results to MLflow. CI runs a smoke subset on every pull request and the full suite nightly. A release is blocked when any threshold in 12.1 fails.

### 12.4 Prompt and agent rules

- Every prompt lives in the repository under `prompts/`, has a version and is covered by at least one test.
- Every LLM output that drives behaviour must validate against a JSON Schema.
- Retrieved text and learner text are always passed inside clearly marked data blocks and are never treated as instructions.
- Agents can call only retrieval, the solver and kernels. They have no shell, file system or open network access.

## 13. Analytics, observability and deployment

Everything except the frontend runs on one k3s node, deployed from GitHub Actions. Product analytics and operational metrics share one Grafana, and the north-star metric is the skin-off transfer rate.

### 13.1 Product analytics

| Event | Fired when | Key properties |
| --- | --- | --- |
| session\_started | A guest or signed-in session opens | is\_new, referrer |
| onboarding\_step\_completed, onboarding\_completed | Each onboarding step ends; the flow finishes | step, duration\_ms, skipped, hobby\_count |
| aim\_submitted, aim\_compiled | An aim is entered and its graph is ready | aim\_type\_mix, concept\_count, cached, duration\_ms |
| hobby\_added, hobby\_removed, hobby\_deepened | The profile changes | source (onboarding, drawer or switcher), qid, depth |
| hobby\_status\_changed | A profiler job changes a hobby’s status | status, duration\_ms, seed |
| pairwise\_choice | A versus pick, reorder or override is recorded | source, weight |
| hobby\_selected | The selector picks a hobby for a concept | concept\_id, fit, mode, verifications\_run, fallback\_plain |
| hobby\_choice\_mode\_changed | The learner changes “How we pick your hobby” | from, to |
| hobby\_overridden | The learner switches hobby for a concept | from, to, verified |
| stage\_entered | A concept enters a loop stage | concept\_id, stage, ladder\_level |
| prediction\_answered | An in-widget prediction is answered | correct |
| build\_submitted | A teach-back is graded | mode (text, voice or graph), green, amber, red, novel, certified |
| probe\_answered, transfer\_answered | A probe or transfer item is answered | correct, item\_id, skinned |
| concept\_level\_changed | A concept changes level | from, to, score |
| mechanic\_started, mechanic\_completed | A mechanic round starts or ends | mechanic, score |
| report\_viewed | The learner opens a report | concept\_id or aim\_id |

- **North-star metric**: skin-off transfer rate, meaning transfer items passed divided by attempted, among concepts whose build was certified.
- **Secondary metrics**: onboarding completion and median duration, hobbies per learner, override rate, transfer rate by selected hobby versus overridden hobby, concepts reaching “Can apply” per active learner per week, D1 and D7 retention, and text versus voice usage.
- **Pipeline**: events land in Postgres. Nightly dbt-core (dbt-postgres adapter) builds marts in an `analytics` schema: onboarding funnel, hobby profiles, selection quality, loop completion, transfer rate, retention cohorts and mode usage. DuckDB is available for ad-hoc notebooks.
- **Experiments**: deterministic hash assignment per learner, for example the number of versus rounds or the order of onboarding steps. Analysis runs in dbt with guardrail metrics (retention and transfer rate must not drop).

### 13.2 Observability

- Metrics: Prometheus with node-exporter and FastAPI instrumentation. Dashboards in Grafana for latency, errors, solver time, LLM calls per provider, memory per pod, transfer rate, onboarding funnel and override rate.
- Logs: structured JSON shipped by Grafana Alloy to Loki, kept 7 days.
- Traces: OpenTelemetry spans for requests and pipeline steps. LLM and agent traces go to MLflow Tracing, which also holds the model registry and eval runs.
- Alerts: Grafana alerting to email for error rate above 2%, p95 latency breaches, disk above 80%, failed nightly backup and failed nightly eval.

### 13.3 Environments and delivery

| Environment | Where | Notes |
| --- | --- | --- |
| local | Docker Compose in WSL2 (Ubuntu) on a laptop | The full stack, including Ollama. CPU-only by default; an optional GPU override for development only (ADR-005) |
| ci | GitHub Actions runners | Postgres service container, tests, eval smoke subset, multi-arch image builds |
| prod | k3s on the OCI Ampere A1 VM, plus Vercel | Single node; TLS through Traefik and cert-manager with a free DuckDNS subdomain |

The delivery pipeline on the main branch:

1. Lint and type checks (ruff, mypy, eslint, tsc).
2. Unit and property tests (pytest with Hypothesis, vitest with fast-check).
3. Integration tests against Docker Compose.
4. End-to-end tests (Playwright) including axe accessibility checks.
5. Eval smoke subset; the full eval suite runs nightly.
6. Multi-arch image build with Docker buildx and push to GHCR.
7. Deploy to k3s with Kustomize over SSH from GitHub Actions. Argo CD is an optional upgrade if memory allows.
8. Post-deploy smoke tests. The frontend deploys through Vercel’s Git integration.

Infrastructure as code: OpenTofu creates the VCN, subnet, security list, the A1 instance (2 OCPU, 12 GB), a block volume and the backup bucket. cloud-init installs k3s. A documented script rebuilds production from scratch within 60 minutes.

### 13.4 Memory budget on the VM

| Pod | Replicas | Memory limit (GB) | Note |
| --- | --- | --- | --- |
| Ollama | 1 | 3.0 | One 3–4B 4-bit model loaded |
| PostgreSQL 16 with pgvector | 1 | 1.5 | shared\_buffers 384 MB |
| Workers | 2 | 0.6 each | Reranker (about 0.1 GB) loaded here; faster-whisper loaded on demand |
| API | 2 | 0.4 each |  |
| k3s system and Traefik | 1 | 0.8 |  |
| Prometheus | 1 | 0.6 | 7-day retention |
| Kernel runner | 1 | 0.5 |  |
| MLflow | 1 | 0.5 |  |
| Loki and Alloy | 1 | 0.4 | 7-day retention |
| Grafana | 1 | 0.3 |  |
| Redis (Valkey) | 1 | 0.25 |  |
| Total |  | 9.85 | Argo CD (about 0.6) only if there is headroom |

## 14. Milestones and acceptance

There are nine milestones, each ending in a demo and an automated acceptance suite. Plain (unskinned) learning works after M1, upfront onboarding and the hobby drawer work after M2, automatic best-fit hobby selection works after M3, and the full Teach-Build-Probe-Transfer loop works after M4.

1. **M0 Foundations**: monorepo, schemas package with codegen (including HobbyProfile, PairwiseChoice, HobbySelection and OnboardingState), Docker Compose stack, CI (lint, types, tests), health endpoints, guest sessions, and clickable onboarding and drawer shells on mock data.
   - `make up` brings every service to healthy.
   - CI is green, and the schema codegen round-trip test passes.
   - An e2e test clicks through the mock onboarding.
2. **M1 Aim Compiler and plain loop**: grounding, Aim Graph compilation and validation, concept map, `code` and `math` kernels, unskinned Transfer items, A2UI renderer with ConceptGraph, TraceStepper, ScenarioCard and MathBlock. First deployment to OCI and Vercel.
   - All 15 golden aims compile and validate.
   - A learner can complete Transfer items for a concept on the live deployment.
3. **M2 Interest Profiler, upfront onboarding and hobby drawer**: entity linking, L0 to L3 trees, cited Hobby Schemas, caching, archetype fallback, seed file and nightly pre-warming, async profiler jobs with `hobby_status` events, the five-step onboarding wired end to end (the preview shows the theme and concept map), versus choices and Bradley-Terry weights, the “+ Add / Edit Hobbies” drawer, and guest-to-account profile merge. Before the onboarding work, a small design system (`docs/design/DESIGN.md` plus Tailwind theme tokens: colours for light and dark, typography, spacing, and styles for cards, buttons, the drawer and chips); onboarding, drawer and Home are built to it and should feel like a polished, game-style app rather than a default template. Screenshots of the key screens go to Akul for approval at the end of M2.
   - Linking accuracy of at least 85% on the 60-string set, and 100% of schema elements cited.
   - Seed picks are Ready on pick at least 95% of the time.
   - Onboarding e2e passes for guests and new accounts; a 5-person usability test shows a median at or under 90 s.
4. **M3 Mapper, Verifier, Teach and Best-Fit Hobby Selector**: CP-SAT generate mode, round-trip test, candidate inferences, misconception probes, boundary card, gate, Teach stage with prediction checks, the selector (fit score, verification cascade, cache, logs), the “Using: {hobby} · Try another hobby” switcher with verified overrides and add-on-the-spot, and the onboarding preview upgraded to a verified mini analogy.
   - At least 80% of golden mappings rated acceptable, and a mutation catch rate of at least 95%.
   - The selector picks an approved hobby in at least 80% of the 40 golden selection cases.
   - The selector’s cheap pass finishes within 1.5 s at p95.
5. **M4 Teach-back loop**: text extractor, graph editor, check mode (red through assumptions and false inferences, amber through extension), novel detection, ladder L1 to L5, probe generation, loop policy with session energy, micro-teach, analogy-only flag using the selector’s next-best hobby.
   - Extractor F1 of at least 0.8.
   - The Bayes’ theorem with Among Us walkthrough passes end to end.
   - Check-mode solve within 300 ms at p95.
6. **M5 Voice, Understanding Report and spaced re-checks**: in-browser Whisper, server fallback, editable transcripts, evidence model, levels, report UI, FSRS re-checks, confidence self-rating.
   - Text and edited-transcript submissions give identical grades.
   - Report numbers match hand-computed fixtures.
7. **M6 Selector quality and onboarding tuning**: the hobby choice mode (FR-SEL-12 to 14: best fit by default, favourites first as a setting, reason label), offline replay harness over `hobby_selections`, fit-weight sensitivity analysis, variety tie-break tuning, the optional learned re-ranker behind a flag, onboarding experiments (such as 2 versus 4 match-ups), and seed-list expansion from search logs.
   - A replay report in MLflow compares hand weights and the re-ranker; the re-ranker is enabled only if it wins.
   - Override rate at or under 25% on golden replays, and each experiment’s analysis is documented.
   - Best-fit mode picks an approved hobby in at least 80% of the 40 golden selection cases; favourites mode keeps its M3 result; override rate is reported per mode.
8. **M7 Mechanics**: Speed-Teach (text and voice), Break the Analogy, Probe Combo, Pair-Map, Analogy Evolution.
   - Each mechanic has an end-to-end test.
   - A contract test confirms no response contains another learner’s data.
9. **M8 Analytics, observability and hardening**: event pipeline, dbt marts (including the onboarding funnel and selection quality), Grafana dashboards, MLflow traces, load test, accessibility audit, security checks, backups and a restore drill, documentation, and a full visual polish pass across every screen, checked on desktop and mobile with screenshots.
   - k6 with 25 learners meets every latency target.
   - axe reports zero serious violations.
   - A restore drill completes within 60 minutes.

### 14.1 Definition of done for every milestone

- All acceptance tests for the milestone pass in CI.
- New requirements are covered by tests whose names include the requirement ID.
- Docs, ADRs and PROGRESS.md are updated.
- A short demo script in `docs/demos/` reproduces the milestone’s main flow.

## 15. Risks and traceability

The largest risk is an analogy that teaches something wrong. The verifier gate, truth kernels and the skin-off Transfer check exist to contain it.

### 15.1 Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| An analogy teaches a misconception | Medium | High | Verifier gate, kernels, misconception probes, skin-off Transfer, analogy-only flag |
| Onboarding feels like a survey and learners drop off | Medium | High | Five short game-style steps, skips, seed hobbies Ready instantly, funnel tracking, usability test before M2 sign-off |
| The selector picks a hobby the learner barely knows | Medium | Medium | Only the learner’s own hobbies are candidates; reason label; one-click “Try another hobby”; overrides feed preferences; “My favourites first” mode; override rate tracked per mode |
| Many hobbies at signup create a burst of profiler jobs | Medium | Medium | Seed pre-warming, 10-hobby cap, 2 concurrent LLM jobs, daily add limit, local-model fallback |
| The local model is too weak for compilation and mapping | High | Medium | Free hosted tiers through the router, caching, self-consistency, later distillation |
| Free API tiers change or disappear | High | Medium | Local-only degraded mode and a provider abstraction |
| OCI reclaims or loses the VM | Medium | High | Infrastructure as code, nightly backups, rebuild within 60 minutes |
| The 12 GB memory ceiling is hit | Medium | Medium | Pod limits (13.4), on-demand speech model, optional components off |
| Niche hobbies have thin sources | Medium | Medium | Archetype fallback schemas, learner description, plain mode |
| Copyright or IP problems | Low | High | Constraint C-8, no hobby assets, attribution for CC-BY-SA text |
| Speech recognition struggles with accents | Medium | Medium | Editable transcript before submit; equal text path; base.en model option |
| Learners game probes | Low | Low | Kernel-checked answers and varied surfaces |
| Scope creep | High | Medium | Out-of-scope list (2.6) and milestone gates |

### 15.2 Traceability

| Area | Requirements | Milestone | Verified by |
| --- | --- | --- | --- |
| Sessions and accounts | FR-ONB-1 to 7 | M0, M1, M2 | Session and merge e2e suite |
| Aim Compiler | FR-AIM-1 to 7 | M1 | Golden-aim eval |
| Truth kernels | FR-KER-1 to 6 | M1 | Kernel contract and differential tests |
| Upfront onboarding | FR-HOB-1 to 11 | M0 (shells), M2 | Onboarding e2e, funnel metrics, usability test |
| Interest Profiler | FR-INT-1 to 10 | M2 | Linking eval, citation test |
| Hobby Profile Manager | FR-PROF-1 to 7 | M0 (shell), M2 | Drawer e2e |
| Mapper and verifier | FR-MAP-1 to 8, FR-VER-1 to 7 | M3 | Mapping eval, mutation suite |
| Best-Fit Hobby Selector | FR-SEL-1 to 14 | M3, M6 (FR-SEL-12 to 14) | Golden selection eval, benchmark, replay report |
| Loop and text teach-back | FR-LOOP-1 to 12, FR-TB-1, 2, 7, 8, 9 | M4 | Walkthrough e2e, extractor eval |
| Voice and Understanding Report | FR-TB-3 to 6, FR-TB-10, FR-UND-1 to 10 | M5 | Parity test, formula fixtures |
| Mechanics | FR-MECH-1 to 7 | M7 | Per-mechanic e2e, contract test |
| Generative UI | FR-UI-1 to 9 | M1 to M7 | Fuzz and visual regression |
| Non-functional | All NFR IDs | M2, M3, M8 | k6, axe, restore drill, coverage gates, funnel dashboard |

Terms used in this document are defined in section 1.4.

## 16. Change log

| Date | Change | Sections | Record |
| --- | --- | --- | --- |
| 2026-12-20 | Revision 2: upfront onboarding, hobby drawer, Best-Fit Hobby Selector | 1.3, 4, 6.1, 9 to 15 | ADR-000 |
| 2026-12-24 | Citations store the exact source text from the passage; near-matches differing by a negation or number are rejected | FR-INT-3 | D-084 |
| 2026-12-24 | Hobby choice mode: “Best fit for each topic” (default) or “My favourites first”; preference only breaks ties in best-fit mode; reason label; chip action renamed “Try another hobby”. Built in M6 | 1.3, 4.4.1 to 4.4.3, FR-SEL-4, 9, 12 to 14, FR-PROF-6, 9.1, 10.1, 13.1, 14, 15 | D-085 |
