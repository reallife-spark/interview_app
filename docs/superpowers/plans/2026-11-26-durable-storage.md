# Durable Storage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add opt-in PostgreSQL + pgvector storage for question memory and budget counters that fails closed and never falls back to in-memory state.

**Architecture:** A new `interview_practice.storage` package exposes `DurableQuestionMemory` and `DurableBudget` behind the current `QuestionMemory` and `GlobalBudget` APIs. Both lazily import `psycopg` and raise `StorageUnavailable` when the driver, DSN or extension is missing. `InterviewEngine` and `process_budget()` select them only when the flag is on; a failure is raised, never caught into an in-memory fallback.

**Tech Stack:** Python 3.11, `psycopg` (optional extra), pgvector, pytest with a fake SQL session.

**Spec:** `docs/superpowers/specs/2026-11-26-portfolio-enhancements-design.md`

## Global Constraints

- No commits; leave all changes uncommitted on `main`.
- Run `./scripts/check.sh` and `git diff --check` after each task.
- No new mandatory dependency: the app works with no `psycopg` installed unless the flag is on.
- Never log or echo the DSN, credentials or stored CV/job-description text.
- Zero limits stay disabled, exactly as in `GlobalBudget` today.
- Import only package entry points; never import `storage._lib` from outside the package.
- No live database claim; end-to-end checks use a fake SQL session.

## Review Focus

- Silent fallback: pinned by a test asserting a configured-but-broken backend raises `StorageUnavailable` and never touches Chroma or `GlobalBudget`.
- DSN leak: pinned by a test asserting an error from a bad DSN does not contain the password.
- Privacy: pinned by a test asserting only question text/metadata is written, never answers, CVs or job descriptions.
- Zero limits: pinned by a test that zero caps remain disabled in `DurableBudget`.
- `process_budget()` singleton: pinned by a test that the flag selects the durable implementation exactly once.

---

### Task 1: Storage package skeleton and fail-closed guard

**Files:**
- Create: `src/interview_practice/storage/__init__.py`
- Create: `src/interview_practice/storage/_lib/__init__.py`
- Create: `src/interview_practice/storage/_lib/postgres.py`
- Test: `tests/test_storage.py`

**Interfaces:**
- Consumes: `Settings`.
- Produces: `StorageUnavailable`; `connect(settings)` returning a thin wrapper; `DurableQuestionMemory`; `DurableBudget`, all re-exported from `interview_practice.storage`.

- [ ] **Step 1: Write failing tests**

```python
import pytest
from interview_practice.config import Settings
from interview_practice.storage import StorageUnavailable, connect

def test_connect_requires_flag_and_dsn() -> None:
    with pytest.raises(StorageUnavailable, match="disabled"):
        connect(Settings(enable_durable_storage=False, database_url="postgres://..."))
    with pytest.raises(StorageUnavailable, match="DATABASE_URL"):
        connect(Settings(enable_durable_storage=True, database_url=""))

def test_connect_error_never_echoes_dsn() -> None:
    with pytest.raises(StorageUnavailable) as exc:
        connect(Settings(enable_durable_storage=True,
                         database_url="postgres://user:SECRET@host/db"))
    assert "SECRET" not in str(exc.value)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_storage.py -v`
Expected: FAIL on missing `interview_practice.storage`.

- [ ] **Step 3: Implement the guard and lazy driver import**

In `config.py` add `enable_durable_storage: bool = False`, `database_url: str = ""`, `pgvector_dimensions: int = 384` and matching `_SETTING_FIELDS` entries. In `storage/_lib/postgres.py`, implement `connect(settings)` that checks the flag and DSN first, then lazily imports `psycopg` inside a `try/except ImportError` raising `StorageUnavailable("psycopg is required...")`. Wrap connection failures in `StorageUnavailable("Could not connect to the configured database")` with no DSN in the message. Re-export from `storage/__init__.py`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_storage.py -v`
Expected: PASS.

### Task 2: DurableQuestionMemory

**Files:**
- Modify: `src/interview_practice/storage/_lib/postgres.py`
- Test: `tests/test_storage.py`

**Interfaces:**
- Consumes: a `connect()` wrapper exposing `execute`, `query_one`, `query_all`, `commit`.
- Produces: `DurableQuestionMemory(settings, *, connection=None)` with `has_near_duplicate(text, *, provider, model, threshold=None) -> bool` and `add_questions(questions, *, provider, model, embedding_function=None) -> None`.

- [ ] **Step 1: Write failing tests**

```python
def test_durable_memory_stores_only_question_text() -> None:
    conn = FakeConnection()
    memory = DurableQuestionMemory(Settings(), connection=conn)
    memory.add_questions(["q1", "q2"], provider="demo", model="m")
    written = " ".join(str(row) for row in conn.written_rows)
    assert "q1" in written and "q2" in written
    assert "answer" not in written.lower()

def test_durable_memory_duplicate_uses_threshold() -> None:
    conn = FakeConnection(nearest_distance=0.05)
    memory = DurableQuestionMemory(Settings(), connection=conn)
    assert memory.has_near_duplicate("q", provider="demo", model="m",
                                     threshold=0.15)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_storage.py -v`
Expected: FAIL on missing `DurableQuestionMemory`.

- [ ] **Step 3: Implement memory with pgvector**

Create the table with `CREATE EXTENSION IF NOT EXISTS vector` and a question table keyed by provider/model with a `vector(dimensions)` column. `add_questions` embeds via the injected embedding function (or raises `StorageUnavailable` if none), inserts only question text plus metadata (provider, model, created_at). `has_near_duplicate` orders by cosine distance and compares against the threshold (default from `settings.question_memory_duplicate_distance`). Never write answers, CVs or job descriptions.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_storage.py -v`
Expected: PASS.

### Task 3: DurableBudget

**Files:**
- Modify: `src/interview_practice/storage/_lib/postgres.py`
- Test: `tests/test_storage.py`

**Interfaces:**
- Consumes: the same connection wrapper; `GlobalBudget` public API.
- Produces: `DurableBudget(connection=None)` with `configure(max_calls_per_day, max_cost_per_day, max_calls_per_minute)`, `acquire()`, `record(usage)`, `snapshot() -> tuple[int, float]`, `reset()`.

- [ ] **Step 1: Write failing tests**

```python
def test_durable_budget_enforces_caps_and_zero_is_disabled() -> None:
    conn = FakeConnection(day_calls=2, day_cost=0.0)
    budget = DurableBudget(connection=conn)
    budget.configure(max_calls_per_day=2, max_cost_per_day=0.0,
                     max_calls_per_minute=0)
    with pytest.raises(RuntimeError, match="limit"):
        budget.acquire()  # already at cap
    budget.configure(max_calls_per_day=0, max_cost_per_day=0.0,
                     max_calls_per_minute=0)
    budget.acquire()  # zero limits disabled

def test_durable_budget_records_once_and_snapshots() -> None:
    budget = DurableBudget(connection=FakeConnection())
    budget.record(usage_with_cost(0.01))
    calls, cost = budget.snapshot()
    assert calls == 1 and abs(cost - 0.01) < 1e-9
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_storage.py -v`
Expected: FAIL on missing `DurableBudget`.

- [ ] **Step 3: Implement transactional counters**

Use SQL `INSERT ... ON CONFLICT` counters for day calls/cost and a recent-call table keyed by timestamp for the per-minute guard. `acquire()` runs inside a transaction and raises the same error text as `GlobalBudget` on a cap. Zero limits skip enforcement. `record()` adds usage in one transaction. `snapshot()` reads the current counters. Match `GlobalBudget` messages exactly so callers and tests stay unchanged.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_storage.py -v`
Expected: PASS.

### Task 4: Wire flag into engine and process_budget

**Files:**
- Modify: `src/interview_practice/session.py`
- Modify: `src/interview_practice/engine.py`
- Modify: `docs/reference/DEPLOYMENT.md`
- Modify: `docs/internal/HANDOFF.md`
- Test: `tests/test_storage.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Consumes: `Settings.enable_durable_storage`, `DurableBudget`, `DurableQuestionMemory`.
- Produces: `process_budget()` returns a `DurableBudget` when the flag is on; `InterviewEngine._get_memory()` returns `DurableQuestionMemory` when the flag is on.

- [ ] **Step 1: Write failing tests**

```python
def test_process_budget_uses_durable_when_enabled(monkeypatch) -> None:
    monkeypatch.setattr("interview_practice.session.connect",
                        lambda settings: FakeConnection())
    budget = process_budget(Settings(enable_durable_storage=True,
                                     database_url="postgres://..."))
    assert isinstance(budget, DurableBudget)

def test_configured_broken_backend_does_not_fall_back(monkeypatch) -> None:
    monkeypatch.setattr("interview_practice.engine.connect",
                        lambda settings: (_ for _ in ()).throw(
                            StorageUnavailable("broken")))
    engine = InterviewEngine(Settings(enable_durable_storage=True,
                                      database_url="postgres://..."))
    with pytest.raises(StorageUnavailable):
        engine._get_memory()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_storage.py tests/test_config.py -v`
Expected: FAIL on the singleton still returning `GlobalBudget`.

- [ ] **Step 3: Implement selection**

In `session.process_budget()`, when `settings.enable_durable_storage` is true, build `DurableBudget` via `connect(settings)`; otherwise keep `GlobalBudget`. A `StorageUnavailable` propagates — never caught. In `engine._get_memory()`, select `DurableQuestionMemory` when the flag is on. Document setup and the fail-closed rule in `docs/reference/DEPLOYMENT.md` (public: flags and behaviour only) and the private DSN details in `docs/internal/HANDOFF.md`.

- [ ] **Step 4: Verify**

Run: `./scripts/check.sh && git diff --check`
Expected: all pass, including documentation links.

- [ ] **Step 5: Leave changes uncommitted**

Do not commit.
