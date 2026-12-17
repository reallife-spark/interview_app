import csv
from dataclasses import replace
from pathlib import Path

import pytest

from interview_practice.config import DEFAULT_MODEL, Settings
from interview_practice.cost import ModelCatalog, ModelInfo
from interview_practice.engine import EngineError, InterviewEngine
from interview_practice.evaluation import (
    CASES,
    HARNESS_JUDGE_MODEL,
    REPEATS,
    EvalCase,
    live_settings,
    model_family,
    run_demo,
    run_live,
    score_questions,
    summarise,
    validate_judge_model,
    write_results,
    write_summary,
)
from interview_practice.prompts.schemas import Question, QuestionSet

ROOT = Path(__file__).resolve().parents[1]


def _question_set(count: int = 3, difficulty: str = "medium") -> QuestionSet:
    return QuestionSet(
        role="AI engineer",
        questions=tuple(
            Question(
                id=f"q{index}",
                category=("technical", "behavioural", "system-design")[index % 3],
                difficulty=difficulty,
                question="How would you evaluate retrieval quality and groundedness?",
                why="Tests a concrete interview skill with a specific practice area.",
                answer_points=("retrieval", "grounding", "release gate"),
            )
            for index in range(1, count + 1)
        ),
    )


def test_score_questions_rewards_shape() -> None:
    case = EvalCase(
        "x",
        "AI engineer",
        "jd",
        "medium",
        3,
        expected_concepts=("retrieval", "groundedness"),
    )
    score = score_questions(_question_set(), case)
    assert score.valid
    assert score.score > 8.0
    assert score.coverage == 0.75
    assert score.concept_coverage == 1.0
    assert score.shape_score > 8.0


def test_score_questions_rejects_empty_set() -> None:
    score = score_questions(QuestionSet("AI engineer", ()), CASES[0])
    assert not score.valid
    assert score.score == 0.0


def test_case_set_is_hand_labelled_and_sized() -> None:
    assert 10 <= len(CASES) <= 20
    assert len({case.id for case in CASES}) == len(CASES)
    assert all(case.expected_concepts for case in CASES)
    assert all(case.job_description.strip() for case in CASES)


def test_run_demo_has_all_rows_repeats_and_a_winner() -> None:
    rows = run_demo()
    assert len(rows) == len(CASES) * 6 * REPEATS
    assert REPEATS == 3
    assert {row.repeat for row in rows} == {1, 2, 3}
    assert all(row.valid for row in rows)
    assert all(row.temperature == Settings().temperature for row in rows)
    assert all(
        row.response_format in {"json_schema", "json_object", "none"}
        for row in rows
    )
    ranking = summarise(rows)
    assert ranking[0][0] == "json_schema"
    assert ranking[0][1] > ranking[-1][1]


def test_results_and_summary_are_written(tmp_path: Path) -> None:
    rows = run_demo()
    results = tmp_path / "results.csv"
    summary = tmp_path / "summary.md"
    write_results(rows, results)
    write_summary(rows, summary, mode="demo", model="scripted")
    with results.open(encoding="utf-8") as handle:
        reader = list(csv.DictReader(handle))
    assert len(reader) == len(CASES) * 6 * REPEATS
    assert "technique" in reader[0]
    assert "repeat" in reader[0]
    text = summary.read_text(encoding="utf-8")
    assert "demo" in text
    assert "json_schema" in text


def test_live_settings_use_the_apps_real_values() -> None:
    base = Settings()
    settings = live_settings(base, "openai/gpt-6-luna")
    assert settings.provider == "openrouter"
    assert settings.temperature == base.temperature
    assert settings.top_p == base.top_p
    assert settings.max_tokens == base.max_tokens
    assert settings.reasoning_effort == base.reasoning_effort


def test_engine_reports_catalog_capabilities() -> None:
    catalog = ModelCatalog(
        models={
            "openai/gpt-6-luna": ModelInfo(
                id="openai/gpt-6-luna",
                supported_parameters=("structured_outputs", "reasoning"),
            )
        }
    )
    engine = InterviewEngine(
        Settings(
            provider="openrouter",
            model="openai/gpt-6-luna",
            openrouter_api_key="test-key",
        ),
        catalog=catalog,
    )
    assert engine.structured_output_mode() == "json_schema"
    assert engine._response_format_for(name="question_set", schema={}) == {
        "type": "json_schema",
        "json_schema": {
            "name": "question_set",
            "strict": True,
            "schema": {},
        },
    }


def test_summarise_shows_variance_and_parse_failures() -> None:
    base = run_demo()[0]
    rows = [
        replace(base, repeat=1, score=8.0, valid=True),
        replace(base, repeat=2, score=6.0, valid=False, notes="parse failure"),
        replace(base, repeat=3, score=10.0, valid=True),
    ]
    entry = summarise(rows)[0]
    assert entry.technique == base.technique
    assert entry.minimum == 6.0
    assert entry.maximum == 10.0
    assert entry.spread == 4.0
    assert entry.repeat_spread == 4.0
    assert entry.parse_failures == 1


def test_summary_records_cost_repeats_and_judge(tmp_path: Path) -> None:
    summary = tmp_path / "summary.md"
    write_summary(
        run_demo(),
        summary,
        mode="live",
        model="openai/gpt-6-luna",
        total_cost=0.0123,
        repeats=REPEATS,
        judge_model=HARNESS_JUDGE_MODEL,
    )
    text = summary.read_text(encoding="utf-8")
    assert "$0.0123" in text
    assert "3 repeats" in text
    assert "anthropic/" in text
    assert "Range" in text
    assert "Limit" in text


def test_judge_model_comes_from_different_family() -> None:
    assert model_family(HARNESS_JUDGE_MODEL) != model_family(DEFAULT_MODEL)
    validate_judge_model(DEFAULT_MODEL, HARNESS_JUDGE_MODEL)
    with pytest.raises(EngineError, match="different family"):
        validate_judge_model(DEFAULT_MODEL, "openai/gpt-6.1-sol")


def test_committed_live_results_and_summary_are_tracked() -> None:
    results = ROOT / "eval" / "results.live.csv"
    summary = ROOT / "eval" / "summary.live.md"
    assert results.is_file() and summary.is_file()
    with results.open(encoding="utf-8") as handle:
        live = list(csv.DictReader(handle))
    assert live
    assert all(row["model"] for row in live)
    text = summary.read_text(encoding="utf-8")
    for label in ("Model", "Date", "Cost", "Limit"):
        assert label in text


def test_live_requires_key(monkeypatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(EngineError, match="OPENROUTER_API_KEY"):
        run_live()
