"""Prompt comparison harness.

The demo mode is a deterministic fixture test of the whole prompt pipeline.
The live mode calls OpenRouter and records the actual model, date and cost.
Neither mode is a general model-quality benchmark.
"""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import NamedTuple

from interview_practice.config import COURSE_MODELS, DEFAULT_MODEL, Settings
from interview_practice.cost import default_catalog, fetch_model_catalog, format_usd
from interview_practice.engine import EngineError, InterviewEngine
from interview_practice.prompts import PROMPT_VERSION, TECHNIQUE_ORDER
from interview_practice.prompts.schemas import QuestionSet
from interview_practice.providers.base import Completion, CompletionRequest
from interview_practice.session import GlobalBudget, SessionState

REPEATS = 3
HARNESS_JUDGE_MODEL = "anthropic/claude-sonnet-5.5"


def _batch_budget() -> GlobalBudget:
    """A batch run is not the public app, so its interactive throttle is off."""
    budget = GlobalBudget()
    budget.configure(
        max_calls_per_day=0,
        max_cost_per_day=0.0,
        max_calls_per_minute=0,
    )
    return budget

CATEGORY_WEIGHT = {
    "technical",
    "behavioural",
    "system-design",
    "role-specific",
    "closing",
}


def model_family(model: str) -> str:
    """Return the provider family portion of an OpenRouter model id."""
    return model.split("/", 1)[0] if "/" in model else "unknown"


def judge_for(scored_model: str) -> str:
    """Choose a configured judge from a different family than the scored model."""
    for candidate in (HARNESS_JUDGE_MODEL, DEFAULT_MODEL):
        if model_family(candidate) != model_family(scored_model):
            return candidate
    raise EngineError("No configured judge model comes from a different family.")


def validate_judge_model(scored_model: str, judge_model: str) -> None:
    """Reject a judge drawn from the same family as the model being scored."""
    if model_family(scored_model) == model_family(judge_model):
        raise EngineError(
            "The judge model must come from a different family than the scored "
            "model."
        )


@dataclass(frozen=True, slots=True)
class EvalCase:
    id: str
    role: str
    job_description: str
    difficulty: str
    count: int
    expected_concepts: tuple[str, ...] = ()


CASES: tuple[EvalCase, ...] = (
    EvalCase(
        id="rag_eval",
        role="AI engineer",
        job_description=(
            "Build and evaluate a RAG service. Own retrieval quality, grounding, "
            "latency, cost and regression gates."
        ),
        difficulty="medium",
        count=3,
        expected_concepts=(
            "retrieval",
            "grounding",
            "latency",
            "cost",
            "regression",
        ),
    ),
    EvalCase(
        id="behavioural",
        role="AI engineer",
        job_description=(
            "Partner with product and research teams. Explain trade-offs, handle "
            "ambiguity and improve the team's evaluation practice."
        ),
        difficulty="medium",
        count=3,
        expected_concepts=(
            "trade-off",
            "feedback",
            "stakeholder",
            "ambiguity",
        ),
    ),
    EvalCase(
        id="system_design",
        role="Senior AI engineer",
        job_description=(
            "Design a prompt-evaluation pipeline for a customer-facing assistant. "
            "Cover versioning, safety, cost and rollback."
        ),
        difficulty="hard",
        count=3,
        expected_concepts=(
            "versioning",
            "safety",
            "cost",
            "rollback",
            "evaluation",
        ),
    ),
    EvalCase(
        id="embeddings",
        role="AI engineer",
        job_description=(
            "Build an embedding pipeline with chunking, a vector index and a "
            "hybrid lexical search fallback."
        ),
        difficulty="medium",
        count=3,
        expected_concepts=("chunking", "embedding", "vector", "lexical", "hybrid"),
    ),
    EvalCase(
        id="guardrails",
        role="AI engineer",
        job_description=(
            "Add rule-based guardrails that detect prompt injection and redact "
            "secrets before a model call."
        ),
        difficulty="medium",
        count=3,
        expected_concepts=("injection", "secret", "redaction", "guardrail"),
    ),
    EvalCase(
        id="budget",
        role="AI engineer",
        job_description=(
            "Enforce session call caps and spend caps that survive a browser "
            "refresh, and report per-call usage."
        ),
        difficulty="medium",
        count=3,
        expected_concepts=("budget", "cap", "usage", "session", "cost"),
    ),
    EvalCase(
        id="structured_output",
        role="AI engineer",
        job_description=(
            "Request strict JSON schemas by capability and validate model output "
            "against shared schemas before using it."
        ),
        difficulty="hard",
        count=3,
        expected_concepts=("schema", "validate", "capability", "json", "strict"),
    ),
    EvalCase(
        id="agent_tools",
        role="AI engineer",
        job_description=(
            "Design an agent that calls tools with typed arguments, retries on "
            "validation failure and reports its reasoning."
        ),
        difficulty="hard",
        count=3,
        expected_concepts=("tool", "argument", "retry", "validation", "agent"),
    ),
    EvalCase(
        id="cache",
        role="AI engineer",
        job_description=(
            "Reduce latency with prompt caching and batching, and explain when a "
            "cache must be invalidated."
        ),
        difficulty="medium",
        count=3,
        expected_concepts=("cache", "latency", "batch", "invalidation"),
    ),
    EvalCase(
        id="monitoring",
        role="Senior AI engineer",
        job_description=(
            "Instrument an LLM service with traces, quality metrics, drift "
            "alerts and an on-call runbook."
        ),
        difficulty="hard",
        count=3,
        expected_concepts=("trace", "metric", "drift", "alert", "runbook"),
    ),
    EvalCase(
        id="privacy",
        role="AI engineer",
        job_description=(
            "Minimise personal data in prompts, honour deletion requests and "
            "choose providers that do not retain prompts."
        ),
        difficulty="medium",
        count=3,
        expected_concepts=("privacy", "minimise", "deletion", "retention", "provider"),
    ),
    EvalCase(
        id="team_collaboration",
        role="AI engineer",
        job_description=(
            "Disagree constructively with a reviewer, incorporate feedback and "
            "explain a trade-off to a non-technical stakeholder."
        ),
        difficulty="easy",
        count=3,
        expected_concepts=("feedback", "trade-off", "stakeholder", "communication"),
    ),
    EvalCase(
        id="incident",
        role="Senior AI engineer",
        job_description=(
            "Walk through a production incident: detect, contain, communicate, "
            "recover and write a blameless post-mortem."
        ),
        difficulty="hard",
        count=3,
        expected_concepts=(
            "incident",
            "contain",
            "communicate",
            "recover",
            "post-mortem",
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class EvalScore:
    valid: bool
    coverage: float
    specificity: float
    difficulty_match: float
    question_length: float
    count_match: float
    concept_coverage: float
    shape_score: float
    score: float
    notes: str


@dataclass(frozen=True, slots=True)
class EvalRow:
    technique: str
    case_id: str
    provider: str
    model: str
    valid: bool
    coverage: float
    specificity: float
    difficulty_match: float
    question_length: float
    count_match: float
    concept_coverage: float
    shape_score: float
    score: float
    cost_usd: float | None
    prompt_version: str
    notes: str
    repeat: int = 1
    temperature: float = Settings().temperature
    response_format: str = "none"


class TechniqueSummary(NamedTuple):
    technique: str
    average: float
    minimum: float
    maximum: float
    valid: int
    total: int
    parse_failures: int
    cost_usd: float
    repeat_spread: float

    @property
    def spread(self) -> float:
        return round(self.maximum - self.minimum, 2)


class ScriptedProvider:
    """Deterministic fixture provider for the offline demo only."""

    name = "demo"

    def __init__(
        self,
        technique: str,
        expected_concepts: tuple[str, ...] = (),
    ) -> None:
        self.technique = technique
        self.expected_concepts = expected_concepts
        self.calls = 0

    def list_models(self) -> list[str]:
        return ["scripted/interview-fixture"]

    def complete(self, request: CompletionRequest) -> Completion:
        self.calls += 1
        prompt = request.messages[-1].content if request.messages else ""
        difficulty = _tag(prompt, "Difficulty") or "medium"
        role = _tag(prompt, "Role") or "AI engineer"
        text = _fixture(
            self.technique,
            role=role,
            difficulty=difficulty,
            expected_concepts=self.expected_concepts,
        )
        return Completion(
            text=text,
            model="scripted/interview-fixture",
            provider=self.name,
            latency_ms=0,
            prompt_tokens=len(prompt) // 4,
            completion_tokens=len(text) // 4,
            total_tokens=(len(prompt) + len(text)) // 4,
            cost_usd=0.0,
            finish_reason="stop",
        )


def score_questions(
    question_set: QuestionSet,
    case: EvalCase,
) -> EvalScore:
    count = len(question_set.questions)
    if count == 0:
        return EvalScore(
            valid=False,
            coverage=0.0,
            specificity=0.0,
            difficulty_match=0.0,
            question_length=0.0,
            count_match=0.0,
            concept_coverage=0.0,
            shape_score=0.0,
            score=0.0,
            notes="empty question set",
        )
    categories = {question.category for question in question_set.questions}
    coverage = min(len(categories & CATEGORY_WEIGHT), 4) / 4
    specificity = sum(
        min(len(question.answer_points), 3) / 3
        for question in question_set.questions
    ) / count
    all_match = all(
        question.difficulty == case.difficulty
        for question in question_set.questions
    )
    difficulty_match = 1.0 if all_match else 0.0
    question_length = sum(
        1.0 if len(question.question) >= 40 else 0.0
        for question in question_set.questions
    ) / count
    count_match = 1.0 if count == case.count else 0.0
    shape_score = 10 * (
        0.30 * coverage
        + 0.30 * specificity
        + 0.15 * difficulty_match
        + 0.15 * question_length
        + 0.10 * count_match
    )
    searchable = " ".join(
        question.question
        + " "
        + question.why
        + " "
        + " ".join(question.answer_points)
        for question in question_set.questions
    ).lower()
    expected = case.expected_concepts
    if expected:
        hits = sum(1 for concept in expected if concept.lower() in searchable)
        concept_coverage = hits / len(expected)
    else:
        concept_coverage = 1.0
    score = 0.5 * shape_score + 0.5 * concept_coverage * 10
    return EvalScore(
        valid=True,
        coverage=coverage,
        specificity=specificity,
        difficulty_match=difficulty_match,
        question_length=question_length,
        count_match=count_match,
        concept_coverage=concept_coverage,
        shape_score=round(shape_score, 2),
        score=round(score, 2),
        notes="parsed",
    )


def run_demo() -> list[EvalRow]:
    rows: list[EvalRow] = []
    settings = Settings(
        provider="demo",
        max_calls=REPEATS * len(CASES) * len(TECHNIQUE_ORDER) + 20,
        max_tokens=350,
        max_output_tokens=350,
    )
    budget = _batch_budget()
    for repeat in range(1, REPEATS + 1):
        for technique in TECHNIQUE_ORDER:
            for case in CASES:
                engine = InterviewEngine(
                    settings,
                    provider=ScriptedProvider(
                        technique,
                        expected_concepts=case.expected_concepts,
                    ),
                    session=SessionState(),
                    catalog=default_catalog(),
                    global_budget=budget,
                )
                try:
                    result = engine.generate_questions(
                        role=case.role,
                        job_description=case.job_description,
                        difficulty=case.difficulty,
                        count=case.count,
                        technique=technique,
                    )
                except (EngineError, ValueError) as exc:
                    rows.append(
                        _invalid_row(
                            technique,
                            case,
                            "demo",
                            "scripted",
                            str(exc),
                            repeat=repeat,
                            temperature=settings.temperature,
                            response_format=engine.structured_output_mode(),
                        )
                    )
                else:
                    score = score_questions(result.question_set, case)
                    rows.append(
                        _row(
                            technique=technique,
                            case=case,
                            provider="demo",
                            model=result.usage.model,
                            score=score,
                            cost=result.usage.cost_usd,
                            repeat=repeat,
                            temperature=settings.temperature,
                            response_format=engine.structured_output_mode(),
                        )
                    )
    return rows


def live_settings(base: Settings, model: str) -> Settings:
    """Build the run settings from the app's real values, not harness overrides."""
    return Settings(
        provider="openrouter",
        model=model,
        temperature=base.temperature,
        top_p=base.top_p,
        max_tokens=base.max_tokens,
        max_output_tokens=base.max_output_tokens,
        reasoning_effort=base.reasoning_effort,
        max_calls=REPEATS * len(CASES) * len(TECHNIQUE_ORDER) + 20,
        session_cost_cap_usd=max(base.session_cost_cap_usd, 2.0),
        openrouter_api_key=base.openrouter_api_key,
        strict_safety=base.strict_safety,
        enable_lexical_rag=base.enable_lexical_rag,
        max_input_chars=base.max_input_chars,
    )


def run_live(*, model: str | None = None, use_judge: bool = False) -> list[EvalRow]:
    base = Settings.from_env()
    selected_model = model or base.model
    if selected_model not in COURSE_MODELS:
        raise EngineError(f"Model must be one of {', '.join(COURSE_MODELS)}")
    if not base.openrouter_api_key:
        raise EngineError("OPENROUTER_API_KEY is required for a live evaluation")
    if use_judge:
        validate_judge_model(selected_model, judge_for(selected_model))
    settings = live_settings(base, selected_model)
    catalog = default_catalog()
    # Keep the price-less catalog so a catalog outage does not abort the run.
    with suppress(Exception):
        catalog = fetch_model_catalog(api_key=base.openrouter_api_key)
    engine = InterviewEngine(
        settings,
        session=SessionState(),
        catalog=catalog,
        global_budget=_batch_budget(),
    )
    rows: list[EvalRow] = []
    for repeat in range(1, REPEATS + 1):
        for technique in TECHNIQUE_ORDER:
            for case in CASES:
                try:
                    result = engine.generate_questions(
                        role=case.role,
                        job_description=case.job_description,
                        difficulty=case.difficulty,
                        count=case.count,
                        technique=technique,
                    )
                except (EngineError, ValueError) as exc:
                    rows.append(
                        _invalid_row(
                            technique,
                            case,
                            "openrouter",
                            selected_model,
                            str(exc),
                            repeat=repeat,
                            temperature=settings.temperature,
                            response_format=engine.structured_output_mode(),
                        )
                    )
                else:
                    score = score_questions(result.question_set, case)
                    rows.append(
                        _row(
                            technique=technique,
                            case=case,
                            provider="openrouter",
                            model=result.usage.model,
                            score=score,
                            cost=result.usage.cost_usd,
                            repeat=repeat,
                            temperature=settings.temperature,
                            response_format=engine.structured_output_mode(),
                        )
                    )
    return rows


def write_results(rows: list[EvalRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(asdict(rows[0]).keys()) if rows else []
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=fieldnames, lineterminator="\n"
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))


def summarise(rows: list[EvalRow]) -> list[TechniqueSummary]:
    grouped: dict[str, list[EvalRow]] = defaultdict(list)
    for row in rows:
        grouped[row.technique].append(row)
    summary: list[TechniqueSummary] = []
    for technique, items in grouped.items():
        scores = [item.score for item in items]
        by_case: dict[str, list[float]] = defaultdict(list)
        for item in items:
            by_case[item.case_id].append(item.score)
        spreads = [
            max(case_scores) - min(case_scores)
            for case_scores in by_case.values()
            if len(case_scores) > 1
        ]
        summary.append(
            TechniqueSummary(
                technique=technique,
                average=round(sum(scores) / len(scores), 2),
                minimum=min(scores),
                maximum=max(scores),
                valid=sum(1 for item in items if item.valid),
                total=len(items),
                parse_failures=sum(1 for item in items if not item.valid),
                cost_usd=round(
                    sum(item.cost_usd or 0.0 for item in items), 6
                ),
                repeat_spread=round(sum(spreads) / len(spreads), 2)
                if spreads
                else 0.0,
            )
        )
    return sorted(summary, key=lambda item: item.average, reverse=True)


def write_summary(
    rows: list[EvalRow],
    path: Path,
    *,
    mode: str,
    model: str,
    total_cost: float | None = None,
    repeats: int = 1,
    judge_model: str = "",
    note: str = "",
    sample_date: date | None = None,
) -> str:
    summary = summarise(rows)
    best = summary[0].technique if summary else "none"
    case_count = len({row.case_id for row in rows}) or len(CASES)
    actual_repeats = max((row.repeat for row in rows), default=repeats)
    judge_line = (
        f"- Judge: **{judge_model}** (different family from the scored model)"
        if judge_model
        else "- Judge: **not used** (deterministic rubric only)"
    )
    cost_label = (
        format_usd(total_cost) if total_cost is not None else "unavailable"
    )
    lines = [
        "# Prompt evaluation",
        "",
        f"- Mode: **{mode}**",
        f"- Date: **{(sample_date or date.today()).isoformat()}**",
        f"- Model: **{model}**",
        f"- Cost: **{cost_label}**",
        f"- Cases: **{case_count}** per technique",
        f"- Repeats per case: **{actual_repeats} "
        f"{'repeats' if actual_repeats != 1 else 'repeat'}**",
        f"- Techniques: **{len(TECHNIQUE_ORDER)}**",
        f"- Prompt version: **{PROMPT_VERSION}**",
        judge_line,
    ]
    if note:
        lines.extend(["", f"> {note}"])
    lines.extend(
        [
            "",
            "## Ranking",
            "",
            "| Rank | Technique | Avg / 10 | Range (min–max) | "
            "Repeat spread | Failures | Valid |",
            "|---:|---|---:|---:|---:|---:|---:|",
        ]
    )
    for index, entry in enumerate(summary, start=1):
        lines.append(
            f"| {index} | {entry.technique} | {entry.average:.2f} | "
            f"{entry.minimum:.2f}–{entry.maximum:.2f} | "
            f"{entry.repeat_spread:.2f} | "
            f"{entry.parse_failures}/{entry.total} | {entry.valid}/{entry.total} |"
        )
    lines.extend(
        [
            "",
            f"**Best in this run:** `{best}`",
            "",
            "## Method",
            "",
            f"Each technique generated question sets for {case_count} hand-labelled",
            f"cases, repeated {actual_repeats} time(s). The rank shows the mean",
            "score with the observed min–max range and within-case repeat spread,",
            "so variance across repeats is visible. The",
            "score is 50% shape and 50% expected-concept coverage. Shape weights",
            "category coverage (30%), answer-point specificity (30%), difficulty",
            "match (15%), question length (15%) and requested count (10%). Live runs",
            "use the app's temperature, response-format capability and reasoning",
            "setting, not a capability-free harness engine.",
            "",
        ]
    )
    if mode == "demo":
        lines.extend(
            [
                "## Limitation",
                "",
                "This is an **offline fixture run**. The scripted provider is designed",
                "to exercise parsing, guardrails and scoring; it is not a live model",
                "comparison. Run `python scripts/evaluate_prompts.py --live` with an",
                "OpenRouter key for a dated live sample.",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "## Limitation",
                "",
                "This is a **small live sample**. It records the model, date, cost and",
                "observed rows, but it does not establish general model quality. All",
                "techniques request a strict schema where the catalog reports the",
                "capability, so parse-failure counts are the evidence for or against a",
                "parser-based reason to keep any default.",
                "",
            ]
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return best


def _row(
    *,
    technique: str,
    case: EvalCase,
    provider: str,
    model: str,
    score: EvalScore,
    cost: float | None,
    repeat: int = 1,
    temperature: float = Settings().temperature,
    response_format: str = "none",
) -> EvalRow:
    return EvalRow(
        technique=technique,
        case_id=case.id,
        provider=provider,
        model=model,
        valid=score.valid,
        coverage=round(score.coverage, 3),
        specificity=round(score.specificity, 3),
        difficulty_match=score.difficulty_match,
        question_length=round(score.question_length, 3),
        count_match=score.count_match,
        concept_coverage=round(score.concept_coverage, 3),
        shape_score=score.shape_score,
        score=score.score,
        cost_usd=cost,
        prompt_version=PROMPT_VERSION,
        notes=score.notes,
        repeat=repeat,
        temperature=temperature,
        response_format=response_format,
    )


def _invalid_row(
    technique: str,
    case: EvalCase,
    provider: str,
    model: str,
    note: str,
    *,
    repeat: int = 1,
    temperature: float = Settings().temperature,
    response_format: str = "none",
) -> EvalRow:
    return EvalRow(
        technique=technique,
        case_id=case.id,
        provider=provider,
        model=model,
        valid=False,
        coverage=0.0,
        specificity=0.0,
        difficulty_match=0.0,
        question_length=0.0,
        count_match=0.0,
        concept_coverage=0.0,
        shape_score=0.0,
        score=0.0,
        cost_usd=None,
        prompt_version=PROMPT_VERSION,
        notes=note[:160],
        repeat=repeat,
        temperature=temperature,
        response_format=response_format,
    )


def load_results(path: Path) -> list[EvalRow]:
    """Read a committed results CSV, filling defaults for older columns."""
    with path.open(newline="", encoding="utf-8") as handle:
        raw = list(csv.DictReader(handle))
    rows: list[EvalRow] = []
    for item in raw:
        values = dict(item)
        values["valid"] = str(values.get("valid", "")).lower() == "true"
        for key in (
            "coverage",
            "specificity",
            "difficulty_match",
            "question_length",
            "count_match",
            "concept_coverage",
            "shape_score",
            "score",
        ):
            values[key] = float(values.get(key) or 0)
        values["cost_usd"] = (
            float(values["cost_usd"]) if values.get("cost_usd") else None
        )
        values["repeat"] = int(values.get("repeat") or 1)
        values["temperature"] = float(
            values.get("temperature") or Settings().temperature
        )
        values["response_format"] = values.get("response_format") or "none"
        allowed = {
            key: value
            for key, value in values.items()
            if key in EvalRow.__dataclass_fields__
        }
        rows.append(EvalRow(**allowed))
    return rows


def _tag(prompt: str, tag: str) -> str | None:
    match = re.search(rf"<{tag}>(.*?)</{tag}>", prompt, re.DOTALL)
    return match.group(1).strip() if match else None


def _fixture(
    technique: str,
    *,
    role: str,
    difficulty: str,
    expected_concepts: tuple[str, ...] = (),
) -> str:
    categories = {
        "zero_shot": ("technical", "technical", "closing"),
        "role_persona": ("technical", "behavioural", "system-design"),
        "few_shot": ("technical", "behavioural", "system-design"),
        "cot": ("technical", "behavioural", "system-design"),
        "json_schema": ("technical", "behavioural", "system-design"),
        "chained": ("technical", "role-specific", "closing"),
    }.get(technique, ("technical", "behavioural", "system-design"))
    points = {
        "zero_shot": 1,
        "role_persona": 2,
        "few_shot": 2,
        "cot": 2,
        "json_schema": 3,
        "chained": 2,
    }.get(technique, 2)
    question_text = {
        "technical": "How would you evaluate retrieval quality and groundedness?",
        "behavioural": "Tell me about a time you changed a design after user feedback.",
        "system-design": "Design a prompt-evaluation pipeline with release gates.",
        "role-specific": "Which AI-engineering trade-off would you prioritise first?",
        "closing": "What questions would you ask the hiring team at the end?",
    }
    concept_count = {
        "zero_shot": 2,
        "role_persona": 4,
        "few_shot": 4,
        "cot": 4,
        "json_schema": 5,
        "chained": 3,
    }.get(technique, 2)
    selected_concepts = expected_concepts[:concept_count]
    why = (
        "This case tests a concrete interview skill and gives the candidate a "
        "specific area to practise."
    )
    if selected_concepts:
        why += " Competencies: " + ", ".join(selected_concepts) + "."
    questions = []
    for index, category in enumerate(categories, start=1):
        questions.append(
            {
                "id": f"q{index}",
                "category": category,
                "difficulty": difficulty,
                "question": question_text[category],
                "why": why,
                "answer_points": [
                    f"point {point} for {category}" for point in range(1, points + 1)
                ],
            }
        )
    return json.dumps({"role": role, "questions": questions}, indent=2)
