# Sarvam architecture

The reference architecture. Keep it in step with the code; record changes in `docs/decisions/`.

## System context

One backend process, one SQLite database, one frontend. A research run is a single asyncio task driven
by a deterministic controller. All external effects pass through the ToolGateway.

```mermaid
flowchart LR
    U[User] --> FE[Frontend<br/>Vite + React + TS]
    FE -- REST + SSE --> API[FastAPI API]
    API --> CTRL[Controller<br/>asyncio state machine]
    CTRL --> PIPE[Pipeline<br/>plan / discover / acquire / extract / claims]
    CTRL --> INTEL[Intel<br/>verify / origins / numeric / conflicts / coverage / challenge / stop]
    CTRL --> SYNTH[Synth<br/>writer / report_verify / render]
    PIPE --> GW[ToolGateway]
    INTEL --> GW
    SYNTH --> GW
    GW -- search / fetch / LLM --> EXT[(External providers<br/>or recorded cache)]
    CTRL --> DB[(SQLite WAL<br/>+ artifact folder)]
    PIPE --> DB
    INTEL --> DB
    SYNTH --> DB
    DB -- events table --> API
```

## Components

| Component | Location | Responsibility |
| --- | --- | --- |
| Frontend | `frontend/` | Renders run state from REST snapshots and the SSE event stream. Types come from `contracts/generated/`. |
| API | `backend/app.py` | Creates runs, streams events, serves state, claim evidence, report, word search and questions (9 endpoints). |
| Controller | `backend/controller.py` | Owns lifecycle, rounds, budgets, retries, wrap-up and the stop decision. |
| ToolGateway | `backend/gateway/` | The only path to search, fetch, LLM. Budgets, SSRF guard, concurrency, typed errors, record/replay. |
| Pipeline | `backend/pipeline/` | Question to stored sources, passages and quote-verified claims. |
| Intel | `backend/intel/` | Claims to assurance state: verdicts, origins, conflicts, coverage, challenge, stop. Deterministic where possible. |
| Synthesis | `backend/synth/` | Verified claims to a report with citations resolvable to stored passages. |
| Store | `backend/store/` | SQLite (WAL, no ORM) system of record; `events` is the audit log and SSE source. |
| Contracts | `contracts/` | Pydantic models are canonical; JSON Schema and TypeScript are generated. |

## Academic runs (CL-41)

An academic run goes through the same states, budgets, stop policy and events. The steps inside them
come from `backend/scholar/`:

| State | Step | What code decides, whatever the model says |
| --- | --- | --- |
| PLAN | `plan.py` | Plan limits, allowed fields, publication years |
| DISCOVER | `find.py`, `identify.py` | One record per paper; screening order and limits; retracted papers and wrong identifiers removed after a Crossref check |
| ACQUIRE | `read.py`, `text.py` | Full text only if it is this paper and a whole paper, else the abstract, marked as such |
| CLAIMS | `read.py` | Quote and number guards on every claim and study-card field; second-hand results; study design needs its own words |
| VERIFY, CONFLICTS | `intel/verify.py`, `judge.py` | A result takes a side only when reader and verifier agree; strength of evidence by fixed rules |
| CHALLENGE | `intel/challenge.py` | Introductions are never evidence for an attack |
| SYNTHESIZE | `write.py`, `export.py` | Only verified, first-hand results from papers that are not retracted or under concern; references from stored records |

The indexes sit behind `ToolGateway.find_papers` and `look_up` (`backend/gateway/scholar.py`), with the
published rate limit of each service.

## Questions about finished research (CL-44)

`backend/ask.py` works on the stored text of one run and never searches or fetches.

- `GET /api/runs/{id}/search`: word search (BM25, exact phrases in quotes) over statements, passages and unread papers. No model call.
- `POST /api/runs/{id}/questions`: the 28 best matching passages, and the abstracts of the best matching papers, go to the `answerer`. Code then drops every point without a stored word-for-word quote, or with a number its passage lacks; the `verifier` judges the rest, unseen by the answerer. No point left means "not covered". If the first look finds nothing, it is repeated once with other words for the same thing.
- A point that repeats earlier research is marked, and an answer made only of those is at most "partly covered".
- Reference-list text and retracted papers are never sent.
- The answer and its cost are a `question.answered` event: outside the run's own usage, counted towards the quota of the person who asked, and kept out of the public event stream.

The same over all of a person's finished live research (CL-47): `GET /api/search`, `POST /api/questions`,
`GET /api/questions`. One `Library` holds up to 60 runs. A paper several runs read has one name, a
passage they share is offered once, and a paper one run knows to be retracted is unusable in all. Every
point and match names its run. The answer is an event on the newest run with `across` set, and is
listed only to the person who asked.

## Adding papers to a finished review (CL-46)

`backend/scholar/grow.py`. `POST /api/runs/{id}/papers` takes papers the run found but did not read, and
links; `POST /api/runs/{id}/papers/file` takes one PDF. The run goes from `completed` back to `running`:

`papers.added` -> fetch or store the text -> read, quote guard, verify -> coverage, conflicts and stop
state again -> new report version -> `papers.read` -> `run.completed`

- No search for further papers and no new challenge. Its own budget: 24 fetches, 60 LLM calls, $0.30, 7 minutes. At most 20 times per review.
- An added paper passes the same checks: retraction, right text for the title, verbatim quotes, the judge.
- The report is replaced only by a complete one. With a failure the earlier version stays, `papers.read` carries the typed failure, and an empty request finishes what was begun.
- A full text for a paper known by its abstract is stored after the abstract, so existing quotes keep their place.
- `run.completed` can therefore occur more than once. The event stream ends only at the last one.

## Runtime lifecycle (10 states)

PLAN -> DISCOVER -> ACQUIRE -> EXTRACT -> CLAIMS -> VERIFY -> ANALYZE -> CHALLENGE -> STOP POLICY -> SYNTHESIZE.

Round 0 runs states 1-7. CHALLENGE creates gap and challenge tasks and loops to DISCOVER on the delta
only, bounded by `MAX_FOLLOWUP_ROUNDS` (the only cycle). At least one challenge round must run; if a hard
limit hits first, the controller takes the wrap-up path (straight to STOP POLICY and SYNTHESIZE) and the
stop card says the challenge was not completed. The controller checks budgets before every gateway call.

## Iterative loop and stop controller

- Coverage is rule-based per slot from independent-origin counts (RED / AMBER / GREEN), never an LLM score. With `trusted_sources` (CL-32) GREEN also needs one supporting source that carries weight for the claim: official, news, research, or a company about itself (`backend/pipeline/trust.py`).
- Marginal gain = slots whose state improved in the last round; zero gain after a completed challenge round ends the run.
- Final state (`SUFFICIENT`, `SUFFICIENT_WITH_CAVEATS`, `INSUFFICIENT`) is a pure function of coverage, conflicts and challenge outcomes, and is recomputed by a unit test for every stored run.
- Hard limits (budget, timeout, user stop) take precedence and trigger wrap-up.

## SSE event flow

Every transition, tool call and decision appends a row to `events` (envelope
`{id, run_id, ts, round, type, step_ms, tokens, cost_usd, payload}`). `GET /api/runs/{id}/events` streams
rows with `id > Last-Event-ID`, so the UI and the audit log are the same data. Replay reproduces the event
sequence except timestamps.

## Frontend / backend boundary

The frontend talks to the backend only through the 9 API endpoints and the event stream, using types
generated from the Pydantic models. It never defines its own domain shapes.

## Status

M0, the G2 intelligence layer and the G3 lifecycle are implemented offline (fixture-driven, fake
providers): contracts incl. the shared addendum, SQLite store, ToolGateway (budgets, SSRF guard,
fetch, structured LLM, record/replay), planner, discover, acquire, extract, claims with the quote
guard, the independent verifier, origin clustering, numeric conflicts, coverage and gap tasks, the
challenge loop with rule-based outcomes (`intel/challenge.py`), the stop policy as a pure function
(`intel/stop.py`), the round-based controller `controller.run_research` (round 0, then follow-up
rounds on the delta only, wrap-up, stop decision, synthesis), the report verifier with certainty
labels (`synth/report_verify.py`), the deterministic renderer and the full API including SSE.
The frontend renders every panel from REST and SSE. Task-level status: the decision log.

Not yet done: a live end-to-end run of the round loop against real providers (search budget and cost
are unmeasured), failure states end to end (T24), recorded canonical runs and offline replay (T25),
the audit sheet (T23), README run command (T26), additions.

Run execution: `POST /api/runs` creates the run (and stores any `pinned_urls` as `found` sources with no
task, CL-20) and, outside the test env, starts `controller.run_research`
as an asyncio task on its own DB connection. SSE (`GET /runs/{id}/events`) polls the events table on
a separate connection and sends `id:` + `data:` frames only. Wrap-up (stop request, soft time, budget
limit, provider outage) skips the remaining stages, scores coverage from what is stored (no LLM
calls) and synthesizes from the evidence already stored. A round in which every search fails counts as a provider outage
(CL-21): tasks are marked blocked and the run ends `blocked`, never as a researched `INSUFFICIENT`.
