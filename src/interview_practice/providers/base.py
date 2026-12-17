"""Provider contract shared by OpenRouter, local and demo modes."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from interview_practice.messages import ChatMessage


class ProviderError(RuntimeError):
    """A provider failure that is safe to show to a user.

    Messages must never contain API keys, authorization headers or raw
    environment values.
    """


@dataclass(frozen=True, slots=True)
class CompletionRequest:
    """One non-streaming completion request at the provider seam."""

    messages: Sequence[ChatMessage]
    model: str
    temperature: float | None
    max_tokens: int | None
    top_p: float | None
    reasoning_effort: str | None = None
    response_format: Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class Completion:
    text: str
    model: str
    provider: str
    latency_ms: int
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float | None = None
    finish_reason: str = ""
    notice: str = ""


@dataclass(frozen=True, slots=True)
class StreamEvent:
    """One streamed delta, or the final completion carrying usage metadata."""

    delta: str = ""
    completion: Completion | None = None


class Provider(Protocol):
    name: str

    def list_models(self) -> list[str]:
        """Return the model IDs this provider currently exposes."""

    def complete(self, request: CompletionRequest) -> Completion:
        """Run one non-streaming completion."""

    def stream(self, request: CompletionRequest) -> Iterator[StreamEvent]:
        """Run one streaming completion; the last event may carry usage."""

    def transcribe(self, audio: bytes, filename: str) -> str:
        """Transcribe one audio clip and return plain text."""
