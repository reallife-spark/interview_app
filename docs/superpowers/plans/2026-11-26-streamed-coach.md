# Streamed Coach Replies Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add opt-in token streaming for Coach replies while keeping guardrails and budget accounting on the same path.

**Architecture:** Extend the `Provider` protocol with `stream()` yielding `StreamEvent`s; adapters parse SSE or use LangChain streaming. `InterviewEngine.stream_chat()` mirrors `chat()`, redacts each chunk, guards the full text and records usage once. The Coach tab uses `st.write_stream` only when the developer setting is on.

**Tech Stack:** Python 3.11, `requests` SSE, LangChain optional runtime, Streamlit `write_stream`, pytest.

**Spec:** `docs/superpowers/specs/2026-11-26-portfolio-enhancements-design.md`

## Global Constraints

- No commits; leave changes uncommitted on `main`.
- Run `./scripts/check.sh` and `git diff --check` after each task.
- Streaming defaults off; the graded non-streaming path must not change.
- No live model claim; all end-to-end checks use a fake SSE transport.
- One budget `acquire()` and one usage `record()` per streamed reply.
- No key, header or canary text in streamed output or errors.

## Review Focus

- Partial token leaks: pinned by a test that a canary/secret-shaped chunk is redacted before yielding.
- Missing usage in a stream: pinned by a test that the call is counted with zero cost and a warning is surfaced.
- Budget exhaustion: pinned by a test that `stream_chat` raises before any chunk is yielded when the guard denies the call.
- Provider errors mid-stream: pinned by a test that a `ProviderError` is converted to `EngineError` and no partial assistant message is stored.
- Streaming toggle off: pinned by an AppTest that the Coach tab still calls `engine.chat`.

---

### Task 1: Provider streaming contract and adapters

**Files:**
- Modify: `src/interview_practice/providers/base.py`
- Modify: `src/interview_practice/providers/_lib/openrouter.py`
- Modify: `src/interview_practice/providers/_lib/local.py`
- Modify: `src/interview_practice/providers/_lib/langchain.py`
- Modify: `src/interview_practice/providers/_lib/demo.py`
- Modify: `src/interview_practice/providers/__init__.py`
- Test: `src/interview_practice/providers/tests/test_providers.py`

**Interfaces:**
- Consumes: `CompletionRequest`, `Completion`, `ProviderError`.
- Produces: `StreamEvent` dataclass with `delta: str = ""` and `completion: Completion | None = None`; `Provider.stream(request: CompletionRequest) -> Iterator[StreamEvent]` on all four adapters.

- [ ] **Step 1: Write failing provider tests**

```python
def test_openrouter_stream_parses_sse_and_returns_completion() -> None:
    response = FakeStreamResponse(
        'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n'
        'data: {"choices":[{"delta":{"content":"lo"}}]}\n\n'
        'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"usage":'
        '{"prompt_tokens":2,"completion_tokens":2}}\n\n'
        "data: [DONE]\n\n"
    )
    provider = OpenRouterProvider("key", session=FakeSession(post_response=response))
    events = list(provider.stream(CompletionRequest(
        messages=[ChatMessage("user", "Hi")], model="m",
        temperature=None, max_tokens=10, top_p=None,
    )))
    assert [event.delta for event in events if event.delta] == ["Hel", "lo"]
    assert events[-1].completion is not None
    assert events[-1].completion.finish_reason == "stop"
```

Add equivalent local-adapter test, a demo-provider test asserting deterministic deltas, and a LangChain test using a fake client with `.stream()`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest src/interview_practice/providers/tests/test_providers.py -v`
Expected: FAIL on missing `stream`.

- [ ] **Step 3: Implement the contract and adapters**

Add `StreamEvent` to `base.py` and `stream` to `Provider`. Native adapters POST with `stream=True` and parse `data:` lines, ignoring `[DONE]`; the final event carries a `Completion` with usage when present, otherwise `cost_usd=None`. `DemoProvider.stream` yields `_chat_reply()` in deterministic word chunks followed by a fixture `Completion`. `LangChainProvider.stream` delegates to `client.stream(messages)` and emits a final `Completion` with no usage. Export `StreamEvent` from `providers/__init__.py`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest src/interview_practice/providers/tests/test_providers.py -v`
Expected: PASS.

### Task 2: Engine stream path

**Files:**
- Modify: `src/interview_practice/config.py`
- Modify: `src/interview_practice/engine.py`
- Modify: `src/interview_practice/session.py`
- Test: `tests/test_streaming.py`

**Interfaces:**
- Consumes: `StreamEvent`, `engine.chat` prompt and guard logic, `process_budget()`.
- Produces: `Settings.enable_streaming: bool = False`; `InterviewEngine.stream_chat(*, user_message: str, history: list[ChatMessage], job_description: str = "", technique: str = DEFAULT_TECHNIQUE, persona: str = DEFAULT_PERSONA, current_question: str = "", current_evaluation: str = "", on_done: Callable[[ChatResult], None] | None = None) -> Iterator[str]`.

- [ ] **Step 1: Write failing tests**

```python
def test_stream_chat_redacts_each_chunk_and_records_once() -> None:
    provider = FakeStreamProvider([
        StreamEvent(delta="hello "),
        StreamEvent(delta="canary-test leaked"),
        StreamEvent(completion=Completion(
            text="", model="m", provider="fake", latency_ms=1,
            cost_usd=0.001,
        )),
    ])
    engine = InterviewEngine(Settings(provider="demo"), provider=provider,
                             session=SessionState(canary="canary-test"))
    chunks = list(engine.stream_chat(user_message="hi", history=[]))
    assert "canary-test" not in "".join(chunks)
    assert engine.session.calls == 1
    assert abs(engine.session.cost_usd - 0.001) < 1e-9
```

Add `test_stream_chat_without_usage_warns_and_counts`, `test_stream_chat_denied_budget_yields_nothing`, and `test_stream_chat_error_does_not_store_message`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_streaming.py -v`
Expected: FAIL on missing `stream_chat`.

- [ ] **Step 3: Implement engine streaming**

Add `enable_streaming` to `Settings` and `_SETTING_FIELDS`. In `stream_chat`, reuse `chat`'s input checks and prompt construction, call `global_budget.acquire()` before iterating, redact each delta with the existing output redaction helper, accumulate the guarded text, then build a `ChatResult` from the final `Completion` (or a zero-cost `Completion` with an "unmetered" warning when absent), call `session.record` once, append the assistant message only after successful completion, and invoke `on_done(result)`. Convert `ProviderError` to `EngineError`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_streaming.py -v`
Expected: PASS.

### Task 3: UI toggle and docs

**Files:**
- Modify: `src/interview_practice/ui/_lib/layout.py`
- Modify: `docs/user/USER_MANUAL.md`
- Test: `src/interview_practice/ui/tests/test_app_smoke.py`

**Interfaces:**
- Consumes: `Settings.enable_streaming`, `engine.stream_chat`.
- Produces: sidebar widget key `enable_streaming`; Coach tab branches on it.

- [ ] **Step 1: Write failing AppTest cases**

Add one test with `enable_streaming=False` asserting `engine.chat` is called, and one with `True` asserting `st.write_stream` receives `engine.stream_chat` output.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest src/interview_practice/ui/tests/test_app_smoke.py -v`
Expected: FAIL on missing toggle.

- [ ] **Step 3: Implement UI and docs**

Add a clearly labelled developer checkbox `Stream Coach replies` bound to `enable_streaming` (default off). In `_coach_tab`, when enabled, render with `st.write_stream(engine.stream_chat(..., on_done=lambda r: st.session_state.__setitem__("chat_warnings", r.warnings)))`; otherwise keep the existing `engine.chat` branch. Document per-chunk redaction and the final full-text guard in `docs/user/USER_MANUAL.md`.

- [ ] **Step 4: Verify**

Run: `./scripts/check.sh && git diff --check`
Expected: all pass.

- [ ] **Step 5: Leave changes uncommitted**

Do not commit.
