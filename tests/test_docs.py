"""Documentation invariants for the root README."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_readme_has_current_mermaid_architecture() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "```mermaid" in text
    block = text.split("```mermaid", 1)[1].split("```", 1)[0]
    for node in (
        "InterviewEngine",
        "providers",
        "prompts",
        "guardrails",
        "tailoring",
        "retrieval",
        "session",
        "reports",
    ):
        assert node in block
