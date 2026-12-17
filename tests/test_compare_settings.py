"""Tests for the settings comparison script's observable output."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "compare_settings", ROOT / "scripts" / "compare_settings.py"
)
assert _SPEC is not None and _SPEC.loader is not None
compare_settings = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(compare_settings)


def test_demo_rows_carry_generated_text_and_fixture_label() -> None:
    rows = compare_settings.run_demo()
    assert len(rows) == len(compare_settings.COMBINATIONS)
    for row in rows:
        assert row["mode"] == "demo"
        assert "fixture" in str(row["source"])
        assert str(row["question_text"]).strip()
        assert str(row["why"]).strip()


def test_text_output_shows_questions_and_labels_fixture_output() -> None:
    rows = compare_settings.run_demo()
    text = compare_settings.format_rows(rows, mode="demo")
    assert "fixture" in text.lower()
    assert "not a model difference" in text.lower()
    for row in rows:
        assert str(row["question_text"]) in text


def test_live_output_is_not_labelled_as_a_fixture() -> None:
    rows = compare_settings.run_demo()
    text = compare_settings.format_rows(rows, mode="live")
    assert "fixture" not in text.lower()
    assert "openrouter" in text.lower()


def test_json_output_includes_generated_question_text(monkeypatch) -> None:
    monkeypatch.setattr(sys, "argv", ["compare_settings.py", "--json"])
    output = io.StringIO()
    with redirect_stdout(output):
        assert compare_settings.main() == 0
    rows = json.loads(output.getvalue())
    assert len(rows) == len(compare_settings.COMBINATIONS)
    assert all(row["question_text"].strip() for row in rows)
    assert all(row["mode"] == "demo" for row in rows)
