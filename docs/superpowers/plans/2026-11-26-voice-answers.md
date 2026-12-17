# Voice Answers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a candidate upload an audio answer, transcribe it, edit the transcript, and evaluate the edited text.

**Architecture:** Extend the `Provider` protocol with `transcribe()`. The engine enforces size, extension and guardrails before calling it. The Practice tab uploads audio, seeds an editable answer text area from the transcript, and evaluates only the edited text. Demo provider returns a labelled fixture; unsupported providers fail clearly without fallback.

**Tech Stack:** Python 3.11, OpenAI-compatible audio transcription endpoint, Streamlit file uploader, pytest.

**Spec:** `docs/superpowers/specs/2026-11-26-portfolio-enhancements-design.md`

## Global Constraints

- No commits; leave changes uncommitted on `main`.
- Run `./scripts/check.sh` and `git diff --check` after each task.
- No browser microphone permission flow; input is an uploaded file.
- No mandatory new dependency; `requests` multipart is already available.
- No fallback to another provider or to demo text when transcription is unsupported.
- No live transcription claim; end-to-end checks use a fake provider.

## Review Focus

- Oversized audio: pinned by a test asserting a clear error before any provider call.
- Unsupported extension: pinned by a test asserting `wav/mp3/m4a/webm` only.
- Secret-shaped transcript: pinned by a test asserting a guardrail warning and no raw secret in session state.
- Unsupported provider or 404: pinned by a test asserting a clear `EngineError`, not a fallback.
- Edited transcript: pinned by an AppTest that edits the seeded text and asserts evaluation uses the edited value.

---

### Task 1: Provider transcription contract

**Files:**
- Modify: `src/interview_practice/providers/base.py`
- Modify: `src/interview_practice/providers/_lib/openrouter.py`
- Modify: `src/interview_practice/providers/_lib/local.py`
- Modify: `src/interview_practice/providers/_lib/langchain.py`
- Modify: `src/interview_practice/providers/_lib/demo.py`
- Test: `src/interview_practice/providers/tests/test_providers.py`

**Interfaces:**
- Consumes: `ProviderError`.
- Produces: `Provider.transcribe(audio: bytes, filename: str, *, model: str = "whisper-1") -> str` on all four adapters.

- [ ] **Step 1: Write failing provider tests**

```python
def test_openrouter_transcription_posts_multipart_and_returns_text() -> None:
    response = FakeResponse({"text": "I would test retrieval quality first."})
    provider = OpenRouterProvider("key", session=FakeSession(post_response=response))
    text = provider.transcribe(b"RIFFfake", "answer.wav")
    assert text == "I would test retrieval quality first."
```

Add a 404 test asserting `ProviderError` contains "transcription not supported", a local-adapter test, and a LangChain test asserting `ProviderError` from `transcribe`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest src/interview_practice/providers/tests/test_providers.py -v`
Expected: FAIL on missing `transcribe`.

- [ ] **Step 3: Implement adapters**

Native adapters POST multipart to `{base_url}/audio/transcriptions` with `model`, `file` and the same auth headers as chat; a 404/405 raises `ProviderError("This provider does not support transcription")`. `DemoProvider.transcribe` returns `"Fixture transcript: I would verify retrieval quality and grounding."`. `LangChainProvider.transcribe` raises the same clear unsupported error. Never log the audio bytes or response headers.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest src/interview_practice/providers/tests/test_providers.py -v`
Expected: PASS.

### Task 2: Engine and Practice tab

**Files:**
- Modify: `src/interview_practice/config.py`
- Modify: `src/interview_practice/engine.py`
- Modify: `src/interview_practice/ui/_lib/layout.py`
- Modify: `docs/user/USER_MANUAL.md`
- Modify: `docs/reference/DEPLOYMENT.md`
- Test: `tests/test_voice_answers.py`
- Test: `src/interview_practice/ui/tests/test_app_smoke.py`

**Interfaces:**
- Consumes: `Provider.transcribe`, `engine.evaluate_answer`, `_practice_tab`.
- Produces: `Settings.max_audio_bytes: int = 10485760`, `Settings.transcription_model: str = "whisper-1"`; `InterviewEngine.transcribe_answer(audio: bytes, filename: str) -> str`; widget key `audio_answer_upload`.

- [ ] **Step 1: Write failing engine tests**

```python
def test_transcribe_answer_checks_size_extension_and_guards() -> None:
    provider = FakeTranscribeProvider("OPENROUTER_API_KEY=leakme spoken answer")
    settings = Settings(provider="demo", max_audio_bytes=8)
    engine = InterviewEngine(settings, provider=provider)
    with pytest.raises(EngineError, match="too large"):
        engine.transcribe_answer(b"123456789", "answer.wav")
    text = engine.transcribe_answer(b"1234", "answer.wav")
    assert "leakme" not in text
    assert any("secret" in warning.lower() for warning in engine.last_warnings)
```

Add `test_unsupported_provider_does_not_fall_back` and `test_transcript_length_is_capped`.

- [ ] **Step 2: Write failing AppTest**

Add a test that sets `at.file_uploader(key="audio_answer_upload")` to a `BytesIO` named `answer.wav`, clicks `transcribe`, then asserts `answer_input` is seeded with the fixture transcript; a second test edits that value and asserts `evaluate_answer` receives the edited text.

- [ ] **Step 3: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_voice_answers.py src/interview_practice/ui/tests/test_app_smoke.py -v`
Expected: FAIL on missing API.

- [ ] **Step 4: Implement engine and UI**

Add the two settings to `config.py` and `_SETTING_FIELDS`. In `engine.transcribe_answer`, validate extension, size, call `provider.transcribe`, run `_check_input` on the transcript, truncate to `MAX_ANSWER_CHARS`, and surface warnings through a `last_warnings` property. In `_practice_tab`, add `st.file_uploader("Voice answer (optional)", key="audio_answer_upload")`, a **Transcribe answer** button that writes the transcript to `st.session_state["answer_input"]` and reruns, and keep the existing editable answer text area with key `answer_input`. Evaluation continues to read that text area.

- [ ] **Step 5: Update docs**

Document the upload flow, the fixture transcript, the edited-text rule and the unsupported-provider error in `docs/user/USER_MANUAL.md`; note the transcription endpoint requirement in `docs/reference/DEPLOYMENT.md`.

- [ ] **Step 6: Verify**

Run: `./scripts/check.sh && git diff --check`
Expected: all pass.

- [ ] **Step 7: Leave changes uncommitted**

Do not commit.
