# Portfolio enhancements — design

Date: 2026-11-26
Issue: `reallife-spark/interview_app#14`
Owner scope (confirmed): durable storage, streamed Coach replies, voice answers,
CV-grounded questions, Mermaid architecture diagram.

## Intent

The graded findings are settled. These five items are portfolio work: they
should make the project more convincing to a reviewer without weakening the
no-fallback provider rule, the shared cost guards, or the documented honesty
about what was actually observed live.

## Goals

- Each selected item is a demoable vertical slice with its own tests and docs.
- No item claims completion from a live model run; mocked end-to-end checks are
  explicit about being mocked.
- Durable storage is opt-in and fail-closed: when enabled and unavailable, the
  app errors clearly and never silently returns to in-memory state.
- Existing demo, OpenRouter and local paths keep their current behaviour when
  the new options are off or unused.

## Non-goals

- No new hosted service, background worker or billing system.
- No mandatory new dependency for ordinary local use.
- No browser microphone permission flow; voice input is an uploaded audio file.
- No live model or live database verification in this terminal-only environment.

## Anti-goals

- A durable backend that silently degrades to Chroma or in-memory counters.
- Streaming that bypasses input/output guardrails or the shared budget.
- A CV field that is echoed into logs, exports or a second provider call.

## Constraints

- Python 3.11+, Streamlit, `requests`, existing `Provider`, `QuestionMemory`,
  `GlobalBudget`, `PromptLibrary` and `InterviewEngine` seams.
- `process_budget()` is a process-wide singleton reused by the engine and tests.
- `./scripts/check.sh` must pass: pytest, Ruff, import linter, teaching links and
  documentation links.
- Docs live under `docs/`; the root README stays the single overview.

## Chosen approach: extend the existing seams

Rejected alternatives were a separate `portfolio/` package (duplicates guard
logic) and an external service (new infra that cannot be verified here). The
owner chose extension of the current seams.

### 1. Mermaid architecture diagram

Add one Mermaid `flowchart` to the root README showing `app.py → ui → engine →
providers / prompts / guardrails / tailoring / retrieval / session / reports`.
It documents the current code, not a planned shape. No test beyond the existing
documentation link check.

### 2. CV-grounded questions

- Add `MAX_CV_CHARS` (default 6000) to the typed settings table.
- Add optional `cv_text` to `InterviewEngine.generate_questions`,
  `PromptLibrary.question_set`, `PromptLibrary.chain_stage_one` and the shared
  template builders. The prompt carries an escaped, capped `<CandidateCV>` block
  and instructs the model to ground questions in both the job description and
  the CV without inventing experience.
- The engine checks CV text with the same input guardrail as a job description
  and appends its keywords to the retrieval query; no extra model call.
- Streamlit **Prepare** gets an optional "CV / résumé" text area.
- Mocked end-to-end test: engine + fixture provider → prompt contains the CV
  block → generated `QuestionSet` is valid and guardrail warnings are surfaced.

### 3. Streamed Coach replies

- Extend `Provider` with `stream(request) -> Iterator[str]`. Native OpenRouter
  and local adapters use `stream=True` and parse OpenAI-compatible SSE `data:
  {...}` lines; `LangChainProvider` uses `client.stream(...)`; `DemoProvider`
  yields deterministic tokens.
- Add `InterviewEngine.stream_chat(...)` mirroring `chat(...)`: same input
  checks, same canary/persona/settings prompt, one budget `acquire()` before the
  call, one usage `record()` after it. If the streamed response carries token
  usage, record it; if it does not, count the call with zero cost and surface a
  warning that the reply was unmetered. Each chunk passes through the existing
  secret/canary redaction before it is yielded; the full accumulated text is
  checked with the output guardrail before it is stored in session history. The
  documented limit is that per-chunk redaction is not a substitute for the final
  full-text guard.
- The Coach tab uses `st.write_stream` when streaming is enabled, then stores
  the final guarded reply. A developer setting toggles streaming; default off so
  the graded path is unchanged.
- Mocked end-to-end test: fake SSE transport → engine yields guarded chunks →
  usage and session message recorded once → AppTest renders the reply.

### 4. Voice answers with editable transcript

- Extend `Provider` with `transcribe(audio: bytes, filename: str) -> str`. Native
  adapters POST multipart to `/v1/audio/transcriptions`; `DemoProvider` returns a
  fixed transcript whose text is documented as a fixture; LangChain is not used
  for transcription and must fail clearly if selected. A 404 or missing endpoint
  is a clear "transcription not supported by this provider" error, never a
  fallback to another provider or to demo text.
- Add `MAX_AUDIO_BYTES` (default 10 MiB) to settings. The engine exposes
  `transcribe_answer(audio, filename)` which enforces size, extension, input
  guardrails and transcript length before returning text.
- The Practice tab adds `st.file_uploader` for `wav/mp3/m4a/webm`, a
  **Transcribe answer** button, and an editable `st.text_area` seeded by the
  transcript. Evaluation always uses the edited text, never the raw upload.
- Mocked end-to-end test: fake provider → engine transcript → edited answer
  flows into `evaluate_answer` → usage recorded once.

### 5. Durable storage

- Add `ENABLE_DURABLE_STORAGE` (bool, default false) and `DATABASE_URL` (text,
  default empty) to the typed settings table, plus `PGVECTOR_DIMENSIONS`
  (default 384).
- New `interview_practice.storage` package exposing `StorageUnavailable`,
  `DurableQuestionMemory` and `DurableBudget`. It imports `psycopg` lazily and
  raises `StorageUnavailable` naming the missing driver/DSN/extension without
  echoing the DSN. It never imports its `_lib` from outside the package.
- `DurableQuestionMemory` implements the two methods the engine uses
  (`has_near_duplicate`, `add_questions`) with pgvector cosine distance and the
  existing `question_memory_duplicate_distance` threshold. It stores only
  question text and metadata, never answers, CVs or job descriptions.
- `DurableBudget` implements the existing `GlobalBudget` public API
  (`configure`, `acquire`, `record`, `snapshot`, `reset`) with transactional SQL
  counters and a recent-call table for the per-minute guard. Zero limits remain
  disabled, exactly as today.
- `InterviewEngine` and `process_budget()` select durable implementations only
  when the flag is true. A failure is raised, never caught into an in-memory
  fallback. With the flag false, Chroma and `GlobalBudget` stay as today.
- Mocked end-to-end test: fake SQL session → duplicate detection → budget
  acquire/record → cap error → no fallback call.

## Order of work

1. Mermaid diagram (smallest, no runtime change).
2. CV grounding.
3. Streamed Coach.
4. Voice answers.
5. Durable storage (highest risk, last).

Each slice gets tests and docs before the next starts. `./scripts/check.sh` and
`git diff --check` run after every slice.

## Left to the builder

- Exact SQL column types, index names and migration statement (`CREATE
  EXTENSION IF NOT EXISTS vector`, `CREATE TABLE IF NOT EXISTS ...`) are builder
  calls, provided they stay inside the storage package and use no secrets in
  logs.
- The Streamlit widget ordering inside the existing tabs is a builder call, as
  long as the graded Prepare/Practice/Coach flows remain reachable.
- Whether the streaming toggle is a checkbox or select is a builder call; it must
  default to off and be named clearly.

## Verification standard

No item is reported complete until a mocked end-to-end test passes and
`./scripts/check.sh` is green. The GitHub comment for #14 will say exactly which
checks were mocked and that no live model or database claim is made.
