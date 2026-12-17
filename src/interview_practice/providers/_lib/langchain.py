"""Optional LangChain LCEL adapter for OpenRouter.

The package is optional. Selecting this runtime without the dependency must
fail clearly; it never falls back to the native adapter.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from typing import Any

from interview_practice.config import Settings
from interview_practice.messages import ChatMessage
from interview_practice.prompts.schemas import (
    SchemaError,
    validate_answer_evaluation,
    validate_interview_rubric,
    validate_judge_score,
    validate_question_set,
)
from interview_practice.providers.base import (
    Completion,
    CompletionRequest,
    ProviderError,
    StreamEvent,
)

try:
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
    from langchain_core.prompts import ChatPromptTemplate
except ImportError:  # pragma: no cover - exercised only without the extra
    AIMessage = HumanMessage = SystemMessage = ChatPromptTemplate = None  # type: ignore[assignment]


VALIDATORS: dict[str, Callable[[Any], Any]] = {
    "question_set": validate_question_set,
    "answer_evaluation": validate_answer_evaluation,
    "interview_rubric": validate_interview_rubric,
    "judge_score": validate_judge_score,
}


def _langchain_messages(messages: list[ChatMessage]) -> list[Any]:
    if (
        AIMessage is None
        or HumanMessage is None
        or SystemMessage is None
        or ChatPromptTemplate is None
    ):
        raise ProviderError(
            "LangChain runtime selected but langchain-core is not installed."
        )
    mapped = []
    for message in messages:
        if message.role == "system":
            mapped.append(SystemMessage(content=message.content))
        elif message.role == "user":
            mapped.append(HumanMessage(content=message.content))
        elif message.role == "assistant":
            mapped.append(AIMessage(content=message.content))
        else:
            raise ProviderError(
                f"Unsupported message role for LangChain: {message.role}."
            )
    return mapped


class LangChainProvider:
    name = "openrouter-langchain"

    def __init__(self, settings: Settings) -> None:
        if settings.provider != "openrouter":
            raise ProviderError("LangChain runtime requires OpenRouter mode.")
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as exc:  # pragma: no cover - optional extra
            raise ProviderError(
                "LangChain runtime selected but langchain-openai is not installed."
            ) from exc
        try:
            self._client = ChatOpenAI(
                model=settings.model,
                api_key=settings.openrouter_api_key,
                base_url="https://openrouter.ai/api/v1",
                temperature=settings.temperature,
                max_tokens=settings.max_tokens,
                top_p=settings.top_p,
                timeout=120,
                default_headers={
                    "HTTP-Referer": settings.openrouter_app_url,
                    "X-Title": "Interview Practice Coach",
                },
            )
        except Exception as exc:
            raise ProviderError(
                "Could not initialise the LangChain OpenRouter client."
            ) from exc

    def list_models(self) -> list[str]:
        raise ProviderError(
            "Model discovery is not available through the LangChain runtime."
        )

    def transcribe(self, audio: bytes, filename: str) -> str:
        raise ProviderError("LangChain runtime does not support transcription")

    def _client_for_request(self, request: CompletionRequest) -> Any:
        """Apply the engine's resolved parameters to a per-call client copy."""
        copier = getattr(self._client, "model_copy", None)
        if copier is None:
            return self._client
        return copier(
            update={
                "temperature": request.temperature,
                "top_p": request.top_p,
                "max_tokens": request.max_tokens,
            }
        )

    def stream(self, request: CompletionRequest) -> Iterator[StreamEvent]:
        started = time.monotonic()
        messages = _langchain_messages(list(request.messages))
        client = self._client_for_request(request)
        parts: list[str] = []
        try:
            for chunk in client.stream(messages):
                content = getattr(chunk, "content", chunk)
                if isinstance(content, list):
                    delta = "".join(
                        part.get("text", "")
                        for part in content
                        if isinstance(part, dict) and isinstance(part.get("text"), str)
                    )
                elif isinstance(content, str):
                    delta = content
                else:
                    delta = ""
                if delta:
                    parts.append(delta)
                    yield StreamEvent(delta=delta)
        except Exception as exc:
            raise ProviderError("LangChain stream failed") from exc
        yield StreamEvent(
            completion=Completion(
                text="".join(parts),
                model=request.model,
                provider=self.name,
                latency_ms=int((time.monotonic() - started) * 1000),
                cost_usd=None,
                finish_reason="stop",
            )
        )

    def complete(self, request: CompletionRequest) -> Completion:
        started = time.monotonic()
        messages = _langchain_messages(list(request.messages))
        prompt = ChatPromptTemplate.from_messages(messages)
        client = self._client_for_request(request)
        response_format = request.response_format
        if response_format is not None and response_format.get("type") == "json_schema":
            schema_info = response_format.get("json_schema") or {}
            name = schema_info.get("name")
            validator = VALIDATORS.get(name)
            schema = schema_info.get("schema")
            if validator is None or schema is None:
                raise ProviderError(
                    f"Unsupported structured output schema: {name}."
                )
            try:
                chain = prompt | client.with_structured_output(
                    schema,
                    method="json_schema",
                    strict=bool(schema_info.get("strict", True)),
                    include_raw=True,
                )
                result = chain.invoke({})
            except Exception as exc:
                raise ProviderError(
                    "The LangChain structured-output chain failed."
                ) from exc
            response = result.get("raw")
            if result.get("parsing_error") is not None or result.get("parsed") is None:
                raise ProviderError(
                    "The LangChain structured output did not match the schema."
                )
            try:
                text = json.dumps(validator(result["parsed"]).to_dict())
            except (SchemaError, TypeError, ValueError) as exc:
                raise ProviderError(
                    "The LangChain structured output did not match the schema."
                ) from exc
        else:
            try:
                response = client.invoke(messages)
            except Exception as exc:
                raise ProviderError(
                    "The LangChain OpenRouter call failed."
                ) from exc
            text = response.content
        if not isinstance(text, str) or not text.strip():
            raise ProviderError("The LangChain runtime returned an empty response.")
        latency_ms = int((time.monotonic() - started) * 1000)
        usage = getattr(response, "usage_metadata", {}) or {}
        prompt_tokens = int(usage.get("input_tokens", 0) or 0)
        completion_tokens = int(usage.get("output_tokens", 0) or 0)
        total_tokens = int(usage.get("total_tokens", 0) or 0) or (
            prompt_tokens + completion_tokens
        )
        metadata = getattr(response, "response_metadata", {}) or {}
        return Completion(
            text=text,
            model=str(metadata.get("model_name") or request.model),
            provider=self.name,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            cost_usd=None,
            finish_reason=str(metadata.get("finish_reason") or ""),
        )
