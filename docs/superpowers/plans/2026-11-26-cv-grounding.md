# CV-Grounded Questions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a candidate supply an optional CV that grounds generated interview questions without extra model calls or leaking into logs.

**Architecture:** Add one typed setting and one optional `cv_text` argument that travels through `InterviewEngine.generate_questions`, `PromptLibrary` and the shared template builders. The prompt carries an escaped, capped `<CandidateCV>` block; the same input guardrail and retrieval query used for a job description cover the CV.

**Tech Stack:** Python 3.11, Streamlit, existing prompt/tailoring seams, pytest.

**Spec:** `docs/superpowers/specs/2026-11-26-portfolio-enhancements-design.md`

## Global Constraints

- No commits; leave all changes uncommitted on `main`.
- Run `./scripts/check.sh` and `git diff --check` after each task.
- No mandatory new dependency.
- No CV content in logs, exports, question memory or error messages.
- Import only package entry points; never import `_lib` from tests outside a package.

## Review Focus

- CV longer than `MAX_CV_CHARS`: pinned by a test asserting the prompt block is capped and a warning is surfaced.
- Secret-shaped CV text: pinned by a test asserting the input guardrail warning appears and the raw secret is not in the prompt.
- Empty CV: pinned by a test asserting no `<CandidateCV>` block is emitted.
- `chained` technique: pinned by a test asserting stage one receives the CV block.
- Streamlit reruns: pinned by an AppTest that sets the CV widget and asserts `generate_questions` receives it.

---

### Task 1: Typed setting and prompt block

**Files:**
- Modify: `src/interview_practice/config.py`
- Modify: `src/interview_practice/prompts/_lib/templates.py`
- Modify: `src/interview_practice/prompts/_lib/library.py`
- Test: `src/interview_practice/prompts/tests/test_prompts.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Consumes: `_SettingSpec`, `_SETTING_FIELDS`, `Settings`, `PromptLibrary`.
- Produces: `Settings.max_cv_chars: int = 6000` with env key `MAX_CV_CHARS`; `PromptLibrary.question_set(..., cv_text: str = "")`; `PromptLibrary.chain_stage_one(..., cv_text: str = "")`.

- [ ] **Step 1: Write failing tests**

In `src/interview_practice/prompts/tests/test_prompts.py`:

```python
def test_question_set_prompt_includes_capped_escaped_cv() -> None:
    messages = PromptLibrary().question_set(
        "json_schema",
        role="AI engineer",
        job_description="Build RAG",
        difficulty="medium",
        count=1,
        canary="canary-test",
        cv_text="<b>A</b>" * 5000,
        max_cv_chars=200,
    )
    user = messages[-1].content
    assert "<CandidateCV>" in user
    assert "&lt;b&gt;" in user
    assert len(user.split("<CandidateCV>", 1)[1].split("</CandidateCV>", 1)[0]) <= 240
```

Add `test_cv_text_adds_no_block_when_empty` asserting `"<CandidateCV>" not in user`, and `test_chain_stage_one_includes_cv` asserting the stage-one user message contains `<CandidateCV>`.

In `tests/test_config.py`, add an assertion that `Settings().max_cv_chars == 6000` and that the declared field set still covers every dataclass field.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest src/interview_practice/prompts/tests/test_prompts.py tests/test_config.py -v`
Expected: FAIL on unexpected `cv_text` / missing `max_cv_chars`.

- [ ] **Step 3: Implement the setting and template argument**

In `config.py`, add `max_cv_chars: int = 6000` to `Settings` and `_SettingSpec("MAX_CV_CHARS", "max_cv_chars", "int")` to `_SETTING_FIELDS`.

In `prompts/_lib/templates.py`, add `def _cv_block(value: str, max_chars: int) -> str` returning `""` for blank input and otherwise an escaped `xml:space="preserve"`-free `<CandidateCV>` block truncated to `max_chars`. Add `cv_text: str = ""` and `max_cv_chars: int = 6000` to `question_set_messages` and `chain_stage_one_messages` and insert the block after the job-description block. Add an instruction to ground questions in the CV without inventing experience.

In `prompts/_lib/library.py`, forward both new arguments.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest src/interview_practice/prompts/tests/test_prompts.py tests/test_config.py -v`
Expected: PASS.

### Task 2: Engine and UI wiring

**Files:**
- Modify: `src/interview_practice/engine.py`
- Modify: `src/interview_practice/ui/_lib/layout.py`
- Modify: `docs/user/USER_MANUAL.md`
- Modify: `docs/reference/PROMPTS.md`
- Test: `tests/test_cv_grounding.py`
- Test: `src/interview_practice/ui/tests/test_app_smoke.py`

**Interfaces:**
- Consumes: `engine.generate_questions`, `PromptLibrary.question_set`, `_sidebar` settings.
- Produces: `InterviewEngine.generate_questions(..., cv_text: str = "")`; Streamlit widget key `cv_text_input`.

- [ ] **Step 1: Write failing engine tests**

```python
def test_generate_questions_uses_cv_and_guards_it() -> None:
    engine = InterviewEngine(Settings(provider="demo"), provider=DemoProvider())
    result = engine.generate_questions(
        role="AI engineer",
        job_description="",
        cv_text="OPENROUTER_API_KEY=leakme\nBuilt RAG evaluation pipelines",
    )
    assert result.question_set.questions
    assert any("secret" in warning.lower() or "redact" in warning.lower()
               for warning in result.warnings)
```

Add `test_cv_content_is_not_in_session_history_or_export` asserting `cv_text` never appears in `session.messages` or exported Markdown.

- [ ] **Step 2: Write failing AppTest**

Add a test that sets `at.text_area(key="cv_text_input").set_value("Built RAG systems")`, clicks `generate`, and asserts the captured `generate_questions` call received `cv_text="Built RAG systems"` via monkeypatch.

- [ ] **Step 3: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_cv_grounding.py src/interview_practice/ui/tests/test_app_smoke.py -v`
Expected: FAIL on unexpected `cv_text`.

- [ ] **Step 4: Implement engine and UI**

Add `cv_text: str = ""` to `generate_questions`. Strip it, truncate to `settings.max_cv_chars`, run `_check_input(cv_text, "CV")`, append its first 500 characters to the retrieval `query`, and pass it to both prompt calls. In `_prepare_tab`, add an optional `st.text_area("CV / résumé (optional)", ... key="cv_text_input")`, store it in `st.session_state`, and pass it to `generate_questions`.

- [ ] **Step 5: Update docs**

Add a short CV section to `docs/user/USER_MANUAL.md` and note the `<CandidateCV>` boundary in `docs/reference/PROMPTS.md`. State that the CV is treated as untrusted data and is not stored.

- [ ] **Step 6: Verify**

Run: `./scripts/check.sh && git diff --check`
Expected: all pass.

- [ ] **Step 7: Leave changes uncommitted**

Do not commit.
