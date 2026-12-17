"""CV-grounded question generation: prompt, guardrails and privacy."""

import json

import pytest

from interview_practice.config import Settings
from interview_practice.engine import EngineError, InterviewEngine
from interview_practice.messages import ChatMessage
from interview_practice.providers.base import Completion, CompletionRequest

QUESTION_JSON = json.dumps(
    {
        "role": "AI engineer",
        "questions": [
            {
                "id": "q1",
                "category": "technical",
                "difficulty": "medium",
                "question": "How do you evaluate RAG?",
                "why": "Core skill.",
                "answer_points": ["retrieval", "grounding"],
            }
        ],
    }
)
STAGE_ONE_TEXT = "- Retrieval evaluation\n- Grounding checks"


class RecordingProvider:
    name = "fake"

    def __init__(self, replies: list[str]) -> None:
        self.replies = replies
        self.calls = 0
        self.all_messages: list[list[ChatMessage]] = []

    def list_models(self) -> list[str]:
        return ["fake/model"]

    def complete(self, request: CompletionRequest) -> Completion:
        self.all_messages.append(list(request.messages))
        index = min(self.calls, len(self.replies) - 1)
        text = self.replies[index]
        self.calls += 1
        return Completion(
            text=text,
            model="fake/model",
            provider="fake",
            latency_ms=1,
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
            cost_usd=None,
        )


def make_engine(provider: RecordingProvider, **overrides) -> InterviewEngine:
    return InterviewEngine(
        Settings(provider="demo", **overrides), provider=provider
    )


def test_generate_questions_uses_cv_in_prompt() -> None:
    provider = RecordingProvider([QUESTION_JSON])
    engine = make_engine(provider)
    result = engine.generate_questions(
        role="AI engineer",
        job_description="",
        cv_text="Shipped RAG systems at Acme",
    )
    assert result.question_set.questions
    user = provider.all_messages[-1][-1].content
    assert "<CandidateCV>" in user
    assert "Shipped RAG systems at Acme" in user


def test_generate_questions_blocks_secret_shaped_cv_without_a_call() -> None:
    provider = RecordingProvider([QUESTION_JSON])
    engine = make_engine(provider)
    with pytest.raises(EngineError, match="blocked"):
        engine.generate_questions(
            role="AI engineer",
            job_description="",
            cv_text="API_KEY=abcdefghijklmnop",
        )
    assert provider.calls == 0


def test_generate_questions_caps_cv_over_limit() -> None:
    provider = RecordingProvider([QUESTION_JSON])
    engine = make_engine(provider, max_cv_chars=50)
    engine.generate_questions(
        role="AI engineer", job_description="", cv_text="A" * 1000
    )
    user = provider.all_messages[-1][-1].content
    block = user.split("<CandidateCV>", 1)[1].split("</CandidateCV>", 1)[0]
    assert len(block.strip()) <= 50


def test_chained_generation_passes_cv_to_stage_one() -> None:
    provider = RecordingProvider([STAGE_ONE_TEXT, QUESTION_JSON])
    engine = make_engine(provider)
    engine.generate_questions(
        role="AI engineer",
        job_description="",
        technique="chained",
        cv_text="Built retrieval systems",
    )
    stage_one_user = provider.all_messages[0][-1].content
    assert "<CandidateCV>" in stage_one_user
    assert "Built retrieval systems" in stage_one_user


def test_cv_text_is_not_stored_in_session_or_warnings() -> None:
    provider = RecordingProvider([QUESTION_JSON])
    engine = make_engine(provider)
    result = engine.generate_questions(
        role="AI engineer",
        job_description="",
        cv_text="Private employer name",
    )
    assert engine.session.messages == []
    assert all("Private employer name" not in warning for warning in result.warnings)
