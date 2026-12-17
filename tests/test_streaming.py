"""Streamed Coach replies keep guardrails and budget accounting in one path."""

from collections.abc import Iterator

import pytest

from interview_practice.config import Settings
from interview_practice.engine import ChatResult, EngineError, InterviewEngine
from interview_practice.providers.base import (
    Completion,
    CompletionRequest,
    ProviderError,
    StreamEvent,
)
from interview_practice.session import GlobalBudget, SessionState

PROMPT = "<Task>Generate</Task> question set"


class FakeStreamProvider:
    name = "fake"

    def __init__(self, events: list[StreamEvent] | None = None, stream_fn=None) -> None:
        self.events = events or []
        self.stream_fn = stream_fn
        self.calls = 0
        self.last_request: CompletionRequest | None = None

    def list_models(self) -> list[str]:
        return ["fake/model"]

    def stream(self, request: CompletionRequest) -> Iterator[StreamEvent]:
        self.calls += 1
        self.last_request = request
        if self.stream_fn is not None:
            yield from self.stream_fn(request)
            return
        yield from self.events


def make_engine(provider: FakeStreamProvider, **overrides) -> InterviewEngine:
    return InterviewEngine(
        Settings(provider="demo", **overrides),
        provider=provider,
        session=SessionState(canary="canary-test"),
        global_budget=GlobalBudget(),
    )


def completion(**overrides) -> Completion:
    values = {
        "text": "hello world",
        "model": "fake/model",
        "provider": "fake",
        "latency_ms": 1,
        "prompt_tokens": 2,
        "completion_tokens": 2,
        "total_tokens": 4,
        "cost_usd": 0.001,
    }
    values.update(overrides)
    return Completion(**values)


def test_stream_chat_redacts_each_chunk_and_records_once() -> None:
    provider = FakeStreamProvider(
        [
            StreamEvent(delta="hello "),
            StreamEvent(delta="canary-test leaked"),
            StreamEvent(completion=completion()),
        ]
    )
    engine = make_engine(provider)
    results: list[ChatResult] = []
    chunks = list(
        engine.stream_chat(
            user_message="hi", history=[], on_done=results.append
        )
    )
    assert "canary-test" not in "".join(chunks)
    assert "[REDACTED:CANARY]" in "".join(chunks)
    assert engine.session.calls == 1
    assert abs(engine.session.cost_usd - 0.001) < 1e-9
    assert len(results) == 1
    assert results[0].reply == "".join(chunks)
    assert "canary-test" not in results[0].reply


def test_stream_chat_without_usage_warns_and_counts() -> None:
    provider = FakeStreamProvider(
        [
            StreamEvent(delta="hello"),
            StreamEvent(completion=completion(
                prompt_tokens=0, completion_tokens=0, total_tokens=0, cost_usd=None
            )),
        ]
    )
    engine = make_engine(provider)
    warnings: list[str] = []
    chunks = list(
        engine.stream_chat(
            user_message="hi",
            history=[],
            on_done=lambda result: warnings.extend(result.warnings),
        )
    )
    assert "".join(chunks) == "hello"
    assert engine.session.calls == 1
    assert engine.session.cost_usd == 0.0
    assert any("unmetered" in warning.lower() for warning in warnings)


def test_stream_chat_denied_budget_yields_nothing() -> None:
    provider = FakeStreamProvider([StreamEvent(delta="never")])
    engine = make_engine(provider)
    engine.global_budget.configure(
        max_calls_per_day=1, max_cost_per_day=0.0, max_calls_per_minute=0
    )
    engine.global_budget.acquire()
    with pytest.raises(EngineError):
        list(engine.stream_chat(user_message="hi", history=[]))
    assert provider.calls == 0


def test_stream_chat_error_does_not_store_message() -> None:
    def broken(_request):
        yield StreamEvent(delta="partial")
        raise ProviderError("boom")

    provider = FakeStreamProvider(stream_fn=broken)
    engine = make_engine(provider)
    with pytest.raises(EngineError):
        list(engine.stream_chat(user_message="hi", history=[]))
    assert engine.session.messages == []


def test_stream_chat_blocks_unsafe_full_text() -> None:
    provider = FakeStreamProvider(
        [
            StreamEvent(delta="API_KEY=abcdefghijklmnop"),
            StreamEvent(completion=completion()),
        ]
    )
    engine = make_engine(provider)
    with pytest.raises(EngineError, match="safety guard"):
        list(engine.stream_chat(user_message="hi", history=[]))
    assert engine.session.messages == []


def test_streaming_defaults_off() -> None:
    assert Settings().enable_streaming is False
