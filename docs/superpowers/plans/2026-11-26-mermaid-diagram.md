# Mermaid Architecture Diagram Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Mermaid architecture diagram to the root README that matches the current code.

**Architecture:** Documentation-only slice. A small test pins the README to a Mermaid block naming the real modules, then the block is added.

**Tech Stack:** Markdown, Mermaid, pytest.

**Spec:** `docs/superpowers/specs/2026-11-26-portfolio-enhancements-design.md`

## Global Constraints

- No commits: the owner asked for uncommitted work on `main`.
- Run `./scripts/check.sh` and `git diff --check` after the slice.
- The root README stays the single overview; detailed docs remain under `docs/`.
- No private paths, account details or secrets in docs.

## Review Focus

- A diagram that describes planned rather than current modules: pinned by asserting `InterviewEngine`, `providers`, `prompts`, `guardrails`, `tailoring`, `retrieval`, `session` and `reports` appear in the Mermaid block.
- Broken Markdown links from the new block: pinned by `scripts/check_doc_links.py` in `./scripts/check.sh`.

---

### Task 1: README Mermaid diagram

**Files:**
- Create: `tests/test_docs.py`
- Modify: `README.md`

**Interfaces:**
- Consumes: existing README architecture list.
- Produces: a `mermaid` fenced block in `README.md`; no runtime API.

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_readme_has_current_mermaid_architecture() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "```mermaid" in text
    block = text.split("```mermaid", 1)[1].split("```", 1)[0]
    for node in (
        "InterviewEngine", "providers", "prompts", "guardrails",
        "tailoring", "retrieval", "session", "reports",
    ):
        assert node in block
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_docs.py -v`
Expected: FAIL on `assert "```mermaid" in text`.

- [ ] **Step 3: Add the diagram**

Replace the prose Architecture section's flow description with a Mermaid `flowchart` using the exact node names from the test. Keep the existing sentence about `_lib` privacy and the link to `src/interview_practice/README.md` below the diagram.

- [ ] **Step 4: Verify**

Run: `.venv/bin/python -m pytest tests/test_docs.py -v && ./scripts/check.sh && git diff --check`
Expected: all pass, including `documentation links: ok`.

- [ ] **Step 5: Leave changes uncommitted**

Do not run `git add` or `git commit`; the owner asked for uncommitted work.
