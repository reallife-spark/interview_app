import json
from dataclasses import replace

import pytest
from langchain_core.runnables import RunnableLambda

from interview_practice.config import Settings
from interview_practice.messages import ChatMessage
from interview_practice.prompts.schemas import (
    QUESTION_SET_JSON_SCHEMA,
)
from interview_practice.providers import (
    CompletionRequest,
    ProviderError,
    build_provider,
)


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, *, get_response=None, post_response=None, post_responses=None):
        self.get_response = get_response
        self.post_response = post_response
        self.post_responses = (
            list(post_responses) if post_responses is not None else None
        )
        self.last_get = None
        self.last_post = None
        self.post_calls = []

    def get(self, url, **kwargs):
        self.last_get = (url, kwargs)
        if self.get_response is None:
            raise AssertionError("unexpected GET")
        return self.get_response

    def post(self, url, **kwargs):
        self.last_post = (url, kwargs)
        self.post_calls.append((url, kwargs))
        if self.post_responses is not None:
            index = min(len(self.post_calls) - 1, len(self.post_responses) - 1)
            return self.post_responses[index]
        if self.post_response is None:
            raise AssertionError("unexpected POST")
        return self.post_response


def _request(**overrides) -> CompletionRequest:
    values = {
        "messages": (ChatMessage("user", "u"),),
        "model": "openai/gpt-6-luna",
        "temperature": 0.7,
        "max_tokens": 50,
        "top_p": 1.0,
    }
    values.update(overrides)
    return CompletionRequest(**values)


def _openrouter_settings() -> Settings:
    return Settings(provider="openrouter", openrouter_api_key="test-key")


def test_langchain_maps_assistant_history_to_ai_message(monkeypatch) -> None:
    captured = []

    class FakeResponse:
        content = "Hello"
        usage_metadata = {"input_tokens": 1, "output_tokens": 2}
        response_metadata = {}

    class FakeClient:
        def invoke(self, messages):
            captured.extend(messages)
            return FakeResponse()

    monkeypatch.setattr(
        "langchain_openai.ChatOpenAI",
        lambda **_kwargs: FakeClient(),
    )
    provider = build_provider(
        replace(_openrouter_settings(), chain_runtime="langchain")
    )
    provider.complete(
        _request(
            messages=(
                ChatMessage("system", "system"),
                ChatMessage("user", "first"),
                ChatMessage("assistant", "reply"),
                ChatMessage("user", "second"),
            )
        )
    )
    assert [type(item).__name__ for item in captured] == [
        "SystemMessage",
        "HumanMessage",
        "AIMessage",
        "HumanMessage",
    ]


def _structured_request():
    return _request(
        messages=(
            ChatMessage("system", "system"),
            ChatMessage("user", "first"),
            ChatMessage("assistant", "reply"),
            ChatMessage("user", "second"),
        ),
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "question_set",
                "strict": True,
                "schema": QUESTION_SET_JSON_SCHEMA,
            },
        },
    )


def _valid_question_payload():
    return {
        "role": "AI engineer",
        "questions": [
            {
                "id": "q1",
                "category": "technical",
                "difficulty": "medium",
                "question": "Explain RAG.",
                "why": "Core topic.",
                "answer_points": ["Retrieval", "Generation"],
            }
        ],
    }


def test_langchain_structured_chain_binds_schema_and_validates(monkeypatch) -> None:
    captured = {}

    class FakeRaw:
        content = ""
        usage_metadata = {"input_tokens": 4, "output_tokens": 6}
        response_metadata = {"model_name": "openai/gpt-6-luna"}

    class FakeClient:
        def with_structured_output(self, schema, **kwargs):
            captured["schema"] = schema
            captured["kwargs"] = kwargs

            def respond(prompt_value):
                captured["chain_input"] = prompt_value
                return {
                    "raw": FakeRaw(),
                    "parsed": _valid_question_payload(),
                    "parsing_error": None,
                }

            return RunnableLambda(respond)

    monkeypatch.setattr(
        "langchain_openai.ChatOpenAI",
        lambda **_kwargs: FakeClient(),
    )
    provider = build_provider(
        replace(_openrouter_settings(), chain_runtime="langchain")
    )
    completion = provider.complete(_structured_request())

    assert captured["schema"] == QUESTION_SET_JSON_SCHEMA
    assert captured["kwargs"]["include_raw"] is True
    assert captured["kwargs"]["method"] == "json_schema"
    chain_messages = captured["chain_input"].to_json()["kwargs"]["messages"]
    assert [type(message).__name__ for message in chain_messages] == [
        "SystemMessage",
        "HumanMessage",
        "AIMessage",
        "HumanMessage",
    ]
    assert json.loads(completion.text) == _valid_question_payload()
    assert completion.prompt_tokens == 4
    assert completion.completion_tokens == 6
    assert completion.model == "openai/gpt-6-luna"


def test_langchain_structured_chain_rejects_invalid_output(monkeypatch) -> None:
    bad = _valid_question_payload()
    bad["questions"][0]["category"] = "wizard"

    class FakeRaw:
        content = ""
        usage_metadata = {}
        response_metadata = {}

    class FakeClient:
        def with_structured_output(self, _schema, **_kwargs):
            return RunnableLambda(
                lambda _prompt: {
                    "raw": FakeRaw(),
                    "parsed": bad,
                    "parsing_error": None,
                }
            )

    monkeypatch.setattr(
        "langchain_openai.ChatOpenAI",
        lambda **_kwargs: FakeClient(),
    )
    provider = build_provider(
        replace(_openrouter_settings(), chain_runtime="langchain")
    )
    with pytest.raises(ProviderError, match="did not match the schema"):
        provider.complete(_structured_request())


def test_langchain_rejects_unknown_message_role(monkeypatch) -> None:
    monkeypatch.setattr(
        "langchain_openai.ChatOpenAI",
        lambda **_kwargs: object(),
    )
    provider = build_provider(
        replace(_openrouter_settings(), chain_runtime="langchain")
    )
    with pytest.raises(ProviderError, match="Unsupported message role"):
        provider.complete(_request(messages=(ChatMessage("tool", "x"),)))


def test_openrouter_requires_key() -> None:
    with pytest.raises(ProviderError, match="OPENROUTER_API_KEY"):
        build_provider(Settings(provider="openrouter", openrouter_api_key=""))


def test_openrouter_complete_shapes_request_and_parses_usage() -> None:
    response = FakeResponse(
        {
            "model": "openai/gpt-6-luna",
            "choices": [
                {
                    "message": {"content": "Hello"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 12,
                "completion_tokens": 3,
                "total_tokens": 15,
                "cost": 0.0001,
            },
        }
    )
    session = FakeSession(post_response=response)
    provider = build_provider(_openrouter_settings(), session=session)
    completion = provider.complete(
        CompletionRequest(
            messages=(
                ChatMessage("system", "s"),
                ChatMessage("user", "u"),
            ),
            model="openai/gpt-6-luna",
            temperature=0.3,
            max_tokens=200,
            top_p=0.9,
            reasoning_effort="low",
            response_format={"type": "json_object"},
        )
    )
    assert completion.text == "Hello"
    assert completion.prompt_tokens == 12
    assert completion.completion_tokens == 3
    assert completion.cost_usd == 0.0001
    assert completion.finish_reason == "stop"
    url, kwargs = session.last_post
    assert url.endswith("/chat/completions")
    assert kwargs["headers"]["Authorization"] == "Bearer test-key"
    assert kwargs["json"]["model"] == "openai/gpt-6-luna"
    assert kwargs["json"]["messages"] == [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "u"},
    ]
    assert kwargs["json"]["reasoning"] == {"effort": "low"}
    assert kwargs["json"]["response_format"] == {"type": "json_object"}


def test_openrouter_omits_none_sampling_parameters() -> None:
    response = FakeResponse(
        {
            "model": "openai/gpt-6-luna",
            "choices": [{"message": {"content": "Hello"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }
    )
    session = FakeSession(post_response=response)
    provider = build_provider(_openrouter_settings(), session=session)
    provider.complete(_request(temperature=None, top_p=None))
    payload = session.last_post[1]["json"]
    assert "temperature" not in payload
    assert "top_p" not in payload


def test_openrouter_http_error_is_safe() -> None:
    provider = build_provider(
        _openrouter_settings(),
        session=FakeSession(post_response=FakeResponse({}, status_code=429)),
    )
    with pytest.raises(ProviderError, match="429"):
        provider.complete(_request())


def test_openrouter_error_body_is_safe() -> None:
    provider = build_provider(
        _openrouter_settings(),
        session=FakeSession(
            post_response=FakeResponse(
                {
                    "error": {
                        "message": "reasoning is not supported for this model"
                    }
                },
                status_code=400,
            )
        ),
    )
    with pytest.raises(ProviderError) as exc:
        provider.complete(_request())
    message = str(exc.value)
    assert "reasoning is not supported" in message
    assert "test-key" not in message


def test_openrouter_retries_without_reasoning_on_reasoning_error() -> None:
    success = FakeResponse(
        {
            "model": "openai/gpt-6-luna",
            "choices": [
                {"message": {"content": "Hello"}, "finish_reason": "stop"}
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 1},
        }
    )
    unsupported = FakeResponse(
        {
            "error": {
                "message": "reasoning effort high is not supported for this model"
            }
        },
        status_code=400,
    )
    session = FakeSession(post_responses=[unsupported, success])
    provider = build_provider(_openrouter_settings(), session=session)
    completion = provider.complete(_request(reasoning_effort="high"))
    assert completion.text == "Hello"
    assert "without reasoning" in completion.notice
    assert len(session.post_calls) == 2
    assert "reasoning" not in session.post_calls[1][1]["json"]
    assert session.post_calls[0][1]["timeout"] == 120.0


def test_openrouter_reports_reasoning_only_empty_content() -> None:
    provider = build_provider(
        _openrouter_settings(),
        session=FakeSession(
            post_response=FakeResponse(
                {
                    "model": "openai/gpt-6-luna",
                    "choices": [
                        {
                            "message": {
                                "content": "",
                                "reasoning": "private reasoning must not be exposed",
                            },
                            "finish_reason": "length",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 323,
                        "completion_tokens": 1200,
                    },
                }
            )
        ),
    )
    with pytest.raises(ProviderError) as exc:
        provider.complete(_request(reasoning_effort="high"))
    message = str(exc.value)
    assert "finish_reason=length" in message
    assert "completion_tokens=1200" in message
    assert "non-reasoning" in message
    assert "private reasoning" not in message


def test_openrouter_lists_models() -> None:
    provider = build_provider(
        _openrouter_settings(),
        session=FakeSession(
            get_response=FakeResponse({"data": [{"id": "b/model"}, {"id": "a/model"}]})
        ),
    )
    assert provider.list_models() == ["a/model", "b/model"]


def test_local_provider_autodetects_model_and_has_no_cost() -> None:
    session = FakeSession(
        get_response=FakeResponse({"data": [{"id": "qwen-local"}]}),
        post_response=FakeResponse(
            {
                "model": "qwen-local",
                "choices": [{"message": {"content": "local answer"}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            }
        ),
    )
    provider = build_provider(
        Settings(
            provider="local",
            local_base_url="http://127.0.0.1:21464/v1",
        ),
        session=session,
    )
    assert provider.list_models() == ["qwen-local"]
    completion = provider.complete(_request(model=""))
    assert completion.text == "local answer"
    assert completion.cost_usd == 0.0
    assert session.last_post[1]["json"]["model"] == "qwen-local"


def test_local_omits_max_tokens_when_uncapped() -> None:
    session = FakeSession(
        post_response=FakeResponse(
            {
                "model": "qwen3-vl-4b-65k:latest",
                "choices": [{"message": {"content": "visible answer"}}],
                "usage": {},
            }
        )
    )
    provider = build_provider(
        Settings(provider="local", local_base_url="http://127.0.0.1:21464/v1"),
        session=session,
    )
    provider.complete(_request(model="qwen3-vl-4b-65k:latest", max_tokens=None))
    assert "max_tokens" not in session.last_post[1]["json"]


def test_local_keeps_max_tokens_when_capped() -> None:
    session = FakeSession(
        post_response=FakeResponse(
            {
                "model": "qwen3-vl-4b-65k:latest",
                "choices": [{"message": {"content": "visible answer"}}],
                "usage": {},
            }
        )
    )
    provider = build_provider(
        Settings(provider="local", local_base_url="http://127.0.0.1:21464/v1"),
        session=session,
    )
    provider.complete(_request(model="qwen3-vl-4b-65k:latest", max_tokens=900))
    assert session.last_post[1]["json"]["max_tokens"] == 900


def test_openrouter_keeps_max_tokens() -> None:
    session = FakeSession(
        post_response=FakeResponse(
            {
                "model": "openai/gpt-6-luna",
                "choices": [{"message": {"content": "ok"}}],
                "usage": {},
            }
        )
    )
    provider = build_provider(_openrouter_settings(), session=session)
    provider.complete(_request(max_tokens=1200))
    assert session.last_post[1]["json"]["max_tokens"] == 1200


def test_factory_local_uses_configured_timeout() -> None:
    provider = build_provider(
        Settings(
            provider="local",
            local_base_url="http://127.0.0.1:21464/v1",
            local_timeout_seconds=330.0,
        )
    )
    assert provider._timeout == 330.0  # noqa: SLF001 - test inspects injected timeout


def test_local_provider_reports_thinking_model_token_cap() -> None:
    session = FakeSession(
        post_response=FakeResponse(
            {
                "model": "qwen3-vl-4b-65k:latest",
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "reasoning": "private reasoning must not be exposed",
                        },
                        "finish_reason": "length",
                    }
                ],
                "usage": {
                    "prompt_tokens": 323,
                    "completion_tokens": 1200,
                    "total_tokens": 1523,
                },
            }
        )
    )
    provider = build_provider(
        Settings(
            provider="local",
            local_base_url="http://127.0.0.1:21464/v1",
            local_model="qwen3-vl-4b-65k:latest",
        ),
        session=session,
    )
    with pytest.raises(ProviderError) as exc:
        provider.complete(_request(model="qwen3-vl-4b-65k:latest"))
    message = str(exc.value)
    assert "finish_reason=length" in message
    assert "completion_tokens=1200" in message
    assert "non-thinking" in message
    assert "private reasoning" not in message


def test_demo_provider_returns_question_json() -> None:
    provider = build_provider(Settings(provider="demo"))
    completion = provider.complete(
        _request(
            messages=(
                ChatMessage("user", "Generate a QuestionSet for an AI engineer"),
            )
        )
    )
    payload = json.loads(completion.text)
    assert payload["role"] == "AI engineer"
    assert len(payload["questions"]) == 3
    assert completion.cost_usd == 0.0


def test_demo_provider_returns_evaluation_json() -> None:
    provider = build_provider(Settings(provider="demo"))
    completion = provider.complete(
        _request(
            messages=(
                ChatMessage("user", "Evaluate this answer and return AnswerEvaluation"),
            )
        )
    )
    payload = json.loads(completion.text)
    assert 0 <= payload["score"] <= 100
    assert "improved_answer" in payload


def test_factory_does_not_fallback_from_local() -> None:
    settings = Settings(provider="local", local_base_url="")
    with pytest.raises(ProviderError, match="LOCAL_BASE_URL"):
        build_provider(settings)


def test_factory_returns_demo() -> None:
    provider = build_provider(Settings(provider="demo"))
    assert provider.name == "demo"
    assert provider.list_models() == ["demo/interview-coach"]


def test_openrouter_uses_configured_app_url() -> None:
    response = FakeResponse(
        {
            "model": "openai/gpt-6-luna",
            "choices": [{"message": {"content": "ok"}}],
            "usage": {},
        }
    )
    settings = Settings(
        provider="openrouter",
        openrouter_api_key="test-key",
        openrouter_app_url="https://example.test/app",
    )
    provider = build_provider(settings, session=FakeSession(post_response=response))
    provider.complete(_request())
    session = provider._session  # noqa: SLF001 - test inspects the injected transport
    assert session.last_post[1]["headers"]["HTTP-Referer"] == "https://example.test/app"


class FakeStreamResponse:
    def __init__(self, lines, status_code=200):
        self._lines = list(lines)
        self.status_code = status_code

    def iter_lines(self):
        return iter(self._lines)


def test_openrouter_stream_parses_sse_and_returns_completion() -> None:
    response = FakeStreamResponse(
        [
            'data: {"choices":[{"delta":{"content":"Hel"}}]}',
            'data: {"choices":[{"delta":{"content":"lo"}}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}],'
            '"usage":{"prompt_tokens":2,"completion_tokens":2}}',
            "data: [DONE]",
            "",
        ]
    )
    provider = build_provider(
        _openrouter_settings(), session=FakeSession(post_response=response)
    )
    events = list(provider.stream(_request()))
    assert [event.delta for event in events if event.delta] == ["Hel", "lo"]
    assert events[-1].completion is not None
    assert events[-1].completion.finish_reason == "stop"
    assert events[-1].completion.prompt_tokens == 2
    assert events[-1].completion.completion_tokens == 2


def test_local_stream_parses_sse_and_returns_completion() -> None:
    response = FakeStreamResponse(
        [
            'data: {"choices":[{"delta":{"content":"local"}}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}',
            "data: [DONE]",
        ]
    )
    settings = Settings(provider="local", local_model="m", local_base_url="http://x/v1")
    provider = build_provider(settings, session=FakeSession(post_response=response))
    events = list(provider.stream(_request(model="m")))
    assert "".join(event.delta for event in events) == "local"
    assert events[-1].completion is not None
    assert events[-1].completion.cost_usd == 0.0


def test_demo_stream_yields_deterministic_tokens() -> None:
    provider = build_provider(Settings(provider="demo"))
    first = "".join(
        event.delta for event in provider.stream(_request(model="demo/interview-coach"))
    )
    second = "".join(
        event.delta for event in provider.stream(_request(model="demo/interview-coach"))
    )
    assert first == second
    assert first.startswith("Demo coach:")


def test_langchain_stream_delegates_to_client_stream(monkeypatch) -> None:
    captured = []

    class FakeClient:
        def stream(self, messages):
            captured.extend(messages)
            yield "Hel"
            yield "lo"

    monkeypatch.setattr(
        "langchain_openai.ChatOpenAI", lambda **_kwargs: FakeClient()
    )
    provider = build_provider(
        replace(_openrouter_settings(), chain_runtime="langchain")
    )
    events = list(provider.stream(_request()))
    assert "".join(event.delta for event in events) == "Hello"
    assert captured


def test_openrouter_transcription_posts_multipart_and_returns_text() -> None:
    response = FakeResponse({"text": "I would test retrieval quality first."})
    provider = build_provider(
        _openrouter_settings(), session=FakeSession(post_response=response)
    )
    text = provider.transcribe(b"RIFFfake", "answer.wav")
    assert text == "I would test retrieval quality first."
    url, kwargs = provider._session.last_post
    assert url.endswith("/audio/transcriptions")
    assert kwargs["files"]["file"][0] == "answer.wav"
    assert kwargs["data"]["model"] == "whisper-1"
    assert "Content-Type" not in kwargs["headers"]


def test_openrouter_transcription_404_is_unsupported() -> None:
    provider = build_provider(
        _openrouter_settings(),
        session=FakeSession(post_response=FakeResponse({}, status_code=404)),
    )
    with pytest.raises(ProviderError, match="does not support transcription"):
        provider.transcribe(b"RIFFfake", "answer.wav")


def test_local_transcription_returns_text() -> None:
    response = FakeResponse({"text": "Local transcript."})
    settings = Settings(
        provider="local", local_model="m", local_base_url="http://x/v1"
    )
    provider = build_provider(settings, session=FakeSession(post_response=response))
    assert provider.transcribe(b"RIFFfake", "answer.wav") == "Local transcript."


def test_demo_transcription_returns_labelled_fixture() -> None:
    provider = build_provider(Settings(provider="demo"))
    text = provider.transcribe(b"RIFFfake", "answer.wav")
    assert text.startswith("Fixture transcript:")
    assert "retrieval" in text.lower()


def test_langchain_transcription_is_unsupported(monkeypatch) -> None:
    monkeypatch.setattr(
        "langchain_openai.ChatOpenAI", lambda **_kwargs: object()
    )
    provider = build_provider(
        replace(_openrouter_settings(), chain_runtime="langchain")
    )
    with pytest.raises(ProviderError, match="does not support transcription"):
        provider.transcribe(b"RIFFfake", "answer.wav")
