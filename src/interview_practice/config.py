"""Configuration and course-level constants.

Environment variables are read here, never printed. The API keys are stored
with ``repr=False`` so an accidental dataclass dump does not leak them.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Literal

ProviderName = Literal["demo", "openrouter", "local"]
ALLOWED_PROVIDERS: tuple[ProviderName, ...] = ("demo", "openrouter", "local")
ChainRuntime = Literal["native", "langchain"]

COURSE_MODELS: tuple[str, ...] = (
    "openai/gpt-6-luna",
    "anthropic/claude-sonnet-5.5",
    "openai/gpt-6.1-sol",
)
DEFAULT_MODEL = COURSE_MODELS[0]
COURSE_EMBEDDING_MODELS: tuple[str, ...] = (
    "qwen/qwen3-embedding-8b",
    "openai/text-embedding-3-small",
    "openai/text-embedding-3-large",
)
ALLOWED_REASONING_EFFORTS: tuple[str, ...] = ("low", "medium", "high")
ALLOWED_CHAIN_RUNTIMES: tuple[ChainRuntime, ...] = ("native", "langchain")
ALLOWED_RESPONSE_STYLES: tuple[str, ...] = ("balanced", "concise", "detailed")

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
LOCAL_BASE_URL = "http://127.0.0.1:21464/v1"
PUBLIC_APP_URL = "https://interviewap-nbsnftcgrwj7yjcm2h658m.streamlit.app/"
APP_URL = PUBLIC_APP_URL
APP_NAME = "Interview Practice Coach"
DEFAULT_IMAGE_MODEL = "google/gemini-3.1-flash-image"
DEFAULT_EMBEDDING_MODEL = COURSE_EMBEDDING_MODELS[0]
DEFAULT_LOCAL_EMBEDDING_MODEL = "nomic-embed-text"
DEFAULT_DOMAIN = "ai_engineering"
DEFAULT_RESPONSE_STYLE = "balanced"


try:
    from dotenv import dotenv_values as _read_dotenv_file
except ImportError:  # pragma: no cover - python-dotenv is a declared dependency
    _read_dotenv_file = None  # type: ignore[assignment]


def _dotenv_values() -> Mapping[str, object]:
    """Read the local .env into a mapping; never mutate ``os.environ``."""
    if _read_dotenv_file is None:
        return {}
    values = _read_dotenv_file(Path(__file__).resolve().parents[2] / ".env")
    return {key: value for key, value in values.items() if value is not None}


@dataclass(frozen=True, slots=True)
class ModelSelection:
    """One option in the learner-facing model selector."""

    key: str
    label: str
    provider: ProviderName
    model: str
    local_model: str = ""


def model_options(
    local_models: Sequence[str] = (),
    *,
    configured_local_model: str = "",
    include_demo: bool = False,
) -> tuple[ModelSelection, ...]:
    """Build one deterministic selector from OpenRouter and agx64.

    Demo is a developer-only option and is included only when ``include_demo``
    is true (``PROVIDER=demo`` in the Streamlit UI).
    """

    options: list[ModelSelection] = []
    if include_demo:
        options.append(
            ModelSelection(
                key="demo",
                label="Demo - deterministic, no network",
                provider="demo",
                model="demo/interview-coach",
            )
        )
    for model in COURSE_MODELS:
        options.append(
            ModelSelection(
                key=f"openrouter:{model}",
                label=f"OpenRouter - {model}",
                provider="openrouter",
                model=model,
            )
        )
    discovered = sorted({value for value in local_models if value})
    if configured_local_model and configured_local_model not in discovered:
        discovered.insert(0, configured_local_model)
    for model in discovered:
        options.append(
            ModelSelection(
                key=f"local:{model}",
                label=f"agx64 - {model}",
                provider="local",
                model=model,
                local_model=model,
            )
        )
    return tuple(options)


def apply_model_selection(
    settings: Settings,
    selection: ModelSelection,
) -> Settings:
    return replace(
        settings,
        provider=selection.provider,
        model=selection.model,
        local_model=selection.local_model,
    )


def selection_for_settings(settings: Settings) -> str:
    if settings.provider == "demo":
        return "demo"
    if settings.provider == "local":
        return f"local:{settings.local_model}"
    return f"openrouter:{settings.model}"


@dataclass(frozen=True, slots=True)
class _SettingSpec:
    """One definition of how an external key maps onto a typed Settings field."""

    env: str
    field: str
    kind: Literal["text", "int", "float", "bool", "choice", "reasoning"]
    allowed: tuple[str, ...] = ()
    mirror: tuple[str, ...] = ()


# The single source of truth for environment variables, .env values and
# Streamlit secrets. Adding a setting means adding one row here.
_SETTING_FIELDS: tuple[_SettingSpec, ...] = (
    _SettingSpec("PROVIDER", "provider", "choice", ALLOWED_PROVIDERS),
    _SettingSpec("OPENROUTER_API_KEY", "openrouter_api_key", "text"),
    _SettingSpec("OPENROUTER_MODEL", "model", "text"),
    _SettingSpec("OPENROUTER_APP_URL", "openrouter_app_url", "text"),
    _SettingSpec(
        "OPENROUTER_TIMEOUT_SECONDS", "openrouter_timeout_seconds", "float"
    ),
    _SettingSpec("TEMPERATURE", "temperature", "float"),
    _SettingSpec("TOP_P", "top_p", "float"),
    _SettingSpec("REASONING_EFFORT", "reasoning_effort", "reasoning"),
    _SettingSpec("STRICT_SAFETY", "strict_safety", "bool"),
    _SettingSpec("ENABLE_LEXICAL_RAG", "enable_lexical_rag", "bool"),
    _SettingSpec("MAX_CALLS", "max_calls", "int"),
    _SettingSpec(
        "MAX_OUTPUT_TOKENS",
        "max_output_tokens",
        "int",
        mirror=("max_tokens",),
    ),
    _SettingSpec("MAX_INPUT_CHARS", "max_input_chars", "int"),
    _SettingSpec("MAX_CV_CHARS", "max_cv_chars", "int"),
    _SettingSpec("SESSION_COST_CAP_USD", "session_cost_cap_usd", "float"),
    _SettingSpec("GLOBAL_MAX_CALLS_PER_DAY", "global_max_calls_per_day", "int"),
    _SettingSpec("GLOBAL_MAX_COST_PER_DAY", "global_max_cost_per_day", "float"),
    _SettingSpec("GLOBAL_RATE_PER_MINUTE", "global_rate_per_minute", "int"),
    _SettingSpec("LOCAL_BASE_URL", "local_base_url", "text"),
    _SettingSpec("LOCAL_API_KEY", "local_api_key", "text"),
    _SettingSpec("LOCAL_MODEL", "local_model", "text"),
    _SettingSpec("LOCAL_UNCAPPED_OUTPUT", "local_uncapped_output", "bool"),
    _SettingSpec("LOCAL_TIMEOUT_SECONDS", "local_timeout_seconds", "float"),
    _SettingSpec("ENABLE_QUESTION_MEMORY", "enable_question_memory", "bool"),
    _SettingSpec("QUESTION_MEMORY_PATH", "question_memory_path", "text"),
    _SettingSpec("EMBEDDING_MODEL", "embedding_model", "text"),
    _SettingSpec("LOCAL_EMBEDDING_MODEL", "local_embedding_model", "text"),
    _SettingSpec("QUESTION_MEMORY_MAX_ITEMS", "question_memory_max_items", "int"),
    _SettingSpec(
        "QUESTION_MEMORY_DUPLICATE_DISTANCE",
        "question_memory_duplicate_distance",
        "float",
    ),
    _SettingSpec("ENABLE_IMAGE_GENERATION", "enable_image_generation", "bool"),
    _SettingSpec("IMAGE_MODEL", "image_model", "text"),
    _SettingSpec("ENABLE_LLM_JUDGE", "enable_llm_judge", "bool"),
    _SettingSpec("ENABLE_STREAMING", "enable_streaming", "bool"),
    _SettingSpec("CHAIN_RUNTIME", "chain_runtime", "choice", ALLOWED_CHAIN_RUNTIMES),
    _SettingSpec("DOMAIN_PROFILE", "domain_profile", "text"),
    _SettingSpec("RESPONSE_STYLE", "response_style", "text"),
)


def _bad_value(spec: _SettingSpec) -> ValueError:
    """Name the key and field without including the rejected value."""
    return ValueError(f"Invalid value for {spec.env} ({spec.field})")


def _coerce_value(spec: _SettingSpec, raw: object, default: object) -> object:
    if spec.kind == "text":
        text = str(raw).strip()
        return text or default
    if spec.kind == "int":
        if isinstance(raw, bool):
            raise _bad_value(spec)
        try:
            return int(str(raw).strip())
        except ValueError as exc:
            raise _bad_value(spec) from exc
    if spec.kind == "float":
        if isinstance(raw, bool):
            raise _bad_value(spec)
        try:
            return float(str(raw).strip())
        except ValueError as exc:
            raise _bad_value(spec) from exc
    if spec.kind == "bool":
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, (int, float)):
            return bool(raw)
        text = str(raw).strip().lower()
        if text in {"1", "true", "yes", "on"}:
            return True
        if text in {"0", "false", "no", "off"}:
            return False
        raise _bad_value(spec)
    text = str(raw).strip()
    if spec.kind == "reasoning":
        text = text.lower()
        if text == "":
            return None
        if text not in ALLOWED_REASONING_EFFORTS:
            raise _bad_value(spec)
        return text
    if text not in spec.allowed:
        raise _bad_value(spec)
    return text


def _apply_source(
    settings: Settings, values: Mapping[str, object]
) -> Settings:
    updates: dict[str, object] = {}
    has_provider = "PROVIDER" in values
    has_openrouter_key = False
    for spec in _SETTING_FIELDS:
        if spec.env not in values:
            continue
        raw = values[spec.env]
        if isinstance(raw, str) and not raw.strip() and spec.kind != "reasoning":
            continue
        value = _coerce_value(spec, raw, getattr(settings, spec.field))
        updates[spec.field] = value
        for mirror in spec.mirror:
            updates[mirror] = value
        if spec.env == "OPENROUTER_API_KEY" and bool(value):
            has_openrouter_key = True
    if has_openrouter_key and not has_provider and settings.provider == "demo":
        updates["provider"] = "openrouter"
    return replace(settings, **updates)


@dataclass(frozen=True, slots=True)
class Settings:
    """Runtime settings for one session.

    ``openrouter_api_key`` and ``local_api_key`` are deliberately excluded
    from ``repr`` and from :meth:`redacted`.
    """

    provider: ProviderName = "demo"
    model: str = DEFAULT_MODEL
    temperature: float = 0.7
    max_tokens: int = 1200
    top_p: float = 1.0
    reasoning_effort: str | None = None
    strict_safety: bool = False
    enable_lexical_rag: bool = False
    max_calls: int = 20
    max_output_tokens: int = 1200
    max_input_chars: int = 8000
    max_cv_chars: int = 6000
    session_cost_cap_usd: float = 0.50
    global_max_calls_per_day: int = 500
    global_max_cost_per_day: float = 5.00
    global_rate_per_minute: int = 30
    openrouter_api_key: str = field(default="", repr=False)
    openrouter_app_url: str = PUBLIC_APP_URL
    openrouter_timeout_seconds: float = 60.0
    local_base_url: str = LOCAL_BASE_URL
    local_api_key: str = field(default="", repr=False)
    local_model: str = ""
    local_uncapped_output: bool = True
    local_timeout_seconds: float = 330.0
    enable_question_memory: bool = False
    question_memory_path: str = ".chroma"
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    local_embedding_model: str = DEFAULT_LOCAL_EMBEDDING_MODEL
    question_memory_max_items: int = 500
    question_memory_duplicate_distance: float = 0.15
    enable_image_generation: bool = False
    image_model: str = DEFAULT_IMAGE_MODEL
    enable_llm_judge: bool = False
    enable_streaming: bool = False
    chain_runtime: ChainRuntime = "native"
    domain_profile: str = DEFAULT_DOMAIN
    response_style: str = DEFAULT_RESPONSE_STYLE

    @classmethod
    def from_sources(
        cls,
        *sources: Mapping[str, object],
        base: Settings | None = None,
    ) -> Settings:
        """Merge typed values from low-to-high precedence sources."""
        settings = base or cls()
        for source in sources:
            settings = _apply_source(settings, source)
        return settings

    @classmethod
    def from_env(cls, *, load_env_file: bool = True) -> Settings:
        """Load .env, then process environment, with the dataclass defaults."""
        sources: list[Mapping[str, object]] = []
        if load_env_file:
            sources.append(_dotenv_values())
        sources.append(os.environ)
        return cls.from_sources(*sources)

    def validate(self) -> None:
        if self.provider == "openrouter":
            if not self.openrouter_api_key:
                raise ValueError("OPENROUTER_API_KEY is required for OpenRouter mode")
            if self.model not in COURSE_MODELS:
                raise ValueError(
                    f"OpenRouter model must be one of {', '.join(COURSE_MODELS)}"
                )
            if not self.openrouter_app_url.startswith(("http://", "https://")):
                raise ValueError("OPENROUTER_APP_URL must be an HTTP(S) URL")
            if self.openrouter_timeout_seconds <= 0:
                raise ValueError("openrouter_timeout_seconds must be positive")
        if self.provider == "local":
            if not self.local_base_url:
                raise ValueError("LOCAL_BASE_URL is required for local mode")
            if self.local_timeout_seconds <= 0:
                raise ValueError("local_timeout_seconds must be positive")
        if not 0.0 <= self.temperature <= 2.0:
            raise ValueError("temperature must be between 0 and 2")
        if not 0.0 <= self.top_p <= 1.0:
            raise ValueError("top_p must be between 0 and 1")
        if self.max_tokens <= 0:
            raise ValueError("max_tokens must be positive")
        if self.max_output_tokens <= 0:
            raise ValueError("max_output_tokens must be positive")
        if self.max_input_chars <= 0:
            raise ValueError("max_input_chars must be positive")
        if self.max_cv_chars <= 0:
            raise ValueError("max_cv_chars must be positive")
        if self.max_calls <= 0:
            raise ValueError("max_calls must be positive")
        if self.session_cost_cap_usd < 0:
            raise ValueError("session_cost_cap_usd must be zero or positive")
        if self.global_max_calls_per_day < 0:
            raise ValueError("global_max_calls_per_day must be zero or positive")
        if self.global_max_cost_per_day < 0:
            raise ValueError("global_max_cost_per_day must be zero or positive")
        if self.global_rate_per_minute < 0:
            raise ValueError("global_rate_per_minute must be zero or positive")
        if not 0.0 <= self.question_memory_duplicate_distance <= 2.0:
            raise ValueError(
                "question_memory_duplicate_distance must be between 0 and 2"
            )
        if self.chain_runtime not in ALLOWED_CHAIN_RUNTIMES:
            raise ValueError(f"chain_runtime must be one of {ALLOWED_CHAIN_RUNTIMES}")
        if self.response_style not in ALLOWED_RESPONSE_STYLES:
            raise ValueError(
                f"response_style must be one of {ALLOWED_RESPONSE_STYLES}"
            )

    def redacted(self) -> dict[str, object]:
        data = asdict(self)
        data["openrouter_api_key"] = "***" if self.openrouter_api_key else ""
        data["local_api_key"] = "***" if self.local_api_key else ""
        return data

    @property
    def has_openrouter_key(self) -> bool:
        return bool(self.openrouter_api_key)


def apply_secret_values(
    settings: Settings,
    values: Mapping[str, object],
) -> Settings:
    """Overlay Streamlit secrets using the same typed declarations as env.

    Secrets have the highest precedence. Unknown keys are ignored and the key
    material is never logged; invalid typed values raise a named ValueError.
    """
    return Settings.from_sources(values, base=settings)
