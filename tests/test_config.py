from dataclasses import fields

import pytest

import interview_practice.config as config
from interview_practice.config import (
    COURSE_MODELS,
    DEFAULT_MODEL,
    Settings,
    apply_secret_values,
)

ENV_NAMES = (
    "PROVIDER",
    "OPENROUTER_API_KEY",
    "OPENROUTER_MODEL",
    "OPENROUTER_TIMEOUT_SECONDS",
    "TEMPERATURE",
    "MAX_OUTPUT_TOKENS",
    "TOP_P",
    "REASONING_EFFORT",
    "STRICT_SAFETY",
    "ENABLE_LEXICAL_RAG",
    "MAX_CALLS",
    "MAX_INPUT_CHARS",
    "SESSION_COST_CAP_USD",
    "LOCAL_BASE_URL",
    "LOCAL_API_KEY",
    "LOCAL_MODEL",
    "LOCAL_UNCAPPED_OUTPUT",
    "LOCAL_TIMEOUT_SECONDS",
    "QUESTION_MEMORY_DUPLICATE_DISTANCE",
)


def _clear(monkeypatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_cv_chars_default_and_round_trip() -> None:
    assert Settings().max_cv_chars == 6000
    settings = apply_secret_values(Settings(provider="demo"), {"MAX_CV_CHARS": "200"})
    assert settings.max_cv_chars == 200


def test_defaults_to_demo_without_key(monkeypatch) -> None:
    _clear(monkeypatch)
    settings = Settings.from_env(load_env_file=False)
    assert settings.provider == "demo"
    assert settings.model == DEFAULT_MODEL
    assert settings.question_memory_duplicate_distance == 0.15
    settings.validate()


def test_question_memory_distance_is_coerced_and_validated() -> None:
    base = Settings(provider="demo")
    settings = apply_secret_values(
        base,
        {"QUESTION_MEMORY_DUPLICATE_DISTANCE": "0.2"},
    )
    assert settings.question_memory_duplicate_distance == 0.2
    with pytest.raises(ValueError, match="duplicate_distance"):
        Settings(question_memory_duplicate_distance=2.5).validate()


def test_openrouter_timeout_is_coerced_and_validated() -> None:
    assert Settings().openrouter_timeout_seconds == 60.0
    settings = apply_secret_values(
        Settings(provider="demo"),
        {"OPENROUTER_TIMEOUT_SECONDS": "120"},
    )
    assert settings.openrouter_timeout_seconds == 120.0
    with pytest.raises(ValueError, match="timeout"):
        Settings(
            provider="openrouter",
            openrouter_api_key="test-key",
            model=DEFAULT_MODEL,
            openrouter_timeout_seconds=0,
        ).validate()


def test_local_uncapped_output_defaults_true_and_is_overridable(monkeypatch) -> None:
    _clear(monkeypatch)
    assert Settings.from_env(load_env_file=False).local_uncapped_output is True
    monkeypatch.setenv("LOCAL_UNCAPPED_OUTPUT", "false")
    assert Settings.from_env(load_env_file=False).local_uncapped_output is False
    secret = apply_secret_values(
        Settings(provider="local"), {"LOCAL_UNCAPPED_OUTPUT": "false"}
    )
    assert secret.local_uncapped_output is False


def test_local_timeout_is_coerced_and_validated() -> None:
    assert Settings().local_timeout_seconds == 330.0
    secret = apply_secret_values(
        Settings(provider="local"), {"LOCAL_TIMEOUT_SECONDS": "420"}
    )
    assert secret.local_timeout_seconds == 420.0
    with pytest.raises(ValueError, match="local_timeout"):
        Settings(provider="local", local_timeout_seconds=0).validate()


def test_key_selects_openrouter(monkeypatch) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    settings = Settings.from_env(load_env_file=False)
    assert settings.provider == "openrouter"
    assert settings.has_openrouter_key
    settings.validate()


def test_redacted_hides_keys() -> None:
    settings = Settings(
        provider="openrouter",
        openrouter_api_key="secret-openrouter",
        local_api_key="secret-local",
    )
    redacted = settings.redacted()
    assert redacted["openrouter_api_key"] == "***"
    assert redacted["local_api_key"] == "***"
    assert "secret-openrouter" not in repr(redacted)
    assert "secret-local" not in repr(redacted)


def test_openrouter_rejects_non_course_model(monkeypatch) -> None:
    _clear(monkeypatch)
    settings = Settings(
        provider="openrouter",
        model="some/other-model",
        openrouter_api_key="test-key",
    )
    try:
        settings.validate()
    except ValueError as exc:
        assert "must be one of" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_course_models_are_the_three_expected_ids() -> None:
    assert COURSE_MODELS == (
        "openai/gpt-6-luna",
        "anthropic/claude-sonnet-5.5",
        "openai/gpt-6.1-sol",
    )


def test_streamlit_secret_enables_openrouter() -> None:
    base = Settings(provider="demo")
    settings = apply_secret_values(
        base,
        {
            "OPENROUTER_API_KEY": "secret-openrouter",
            "OPENROUTER_MODEL": "anthropic/claude-sonnet-5.5",
        },
    )
    assert settings.provider == "openrouter"
    assert settings.openrouter_api_key == "secret-openrouter"
    assert settings.model == "anthropic/claude-sonnet-5.5"
    assert "secret-openrouter" not in repr(settings)
    settings.validate()


def test_streamlit_secret_does_not_override_local_provider() -> None:
    base = Settings(
        provider="local",
        local_base_url="http://127.0.0.1:21464/v1",
    )
    settings = apply_secret_values(base, {"OPENROUTER_API_KEY": "secret-openrouter"})
    assert settings.provider == "local"
    assert settings.openrouter_api_key == "secret-openrouter"


def test_streamlit_numeric_and_boolean_secrets_are_applied() -> None:
    base = Settings(provider="demo")
    settings = apply_secret_values(
        base,
        {
            "MAX_CALLS": "7",
            "MAX_OUTPUT_TOKENS": "900",
            "SESSION_COST_CAP_USD": "1.25",
            "STRICT_SAFETY": "true",
            "OPENROUTER_APP_URL": "https://example.test/app",
        },
    )
    assert settings.max_calls == 7
    assert settings.max_output_tokens == 900
    assert settings.max_tokens == 900
    assert settings.session_cost_cap_usd == 1.25
    assert settings.strict_safety is True
    assert settings.openrouter_app_url == "https://example.test/app"


def test_settings_reject_invalid_caps() -> None:
    import pytest

    with pytest.raises(ValueError, match="max_calls"):
        Settings(max_calls=0).validate()
    with pytest.raises(ValueError, match="session_cost_cap_usd"):
        Settings(session_cost_cap_usd=-1).validate()


def test_sources_merge_with_secrets_highest_precedence(monkeypatch) -> None:
    _clear(monkeypatch)
    monkeypatch.setattr(
        config,
        "_dotenv_values",
        lambda: {"TEMPERATURE": "0.2", "MAX_CALLS": "3"},
    )
    monkeypatch.setenv("TEMPERATURE", "1.1")
    settings = Settings.from_env()
    assert settings.temperature == 1.1
    assert settings.max_calls == 3
    merged = apply_secret_values(settings, {"TEMPERATURE": "1.5"})
    assert merged.temperature == 1.5


def test_invalid_secret_value_names_key_without_leaking_value() -> None:
    with pytest.raises(ValueError, match="MAX_CALLS") as exc:
        apply_secret_values(Settings(), {"MAX_CALLS": "not-a-number"})
    assert "not-a-number" not in str(exc.value)


def test_invalid_environment_boolean_fails_clearly(monkeypatch) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("STRICT_SAFETY", "maybe")
    with pytest.raises(ValueError, match="STRICT_SAFETY"):
        Settings.from_env(load_env_file=False)


def test_secret_keys_list_is_gone() -> None:
    assert not hasattr(config, "SECRET_KEYS")


def test_one_field_declaration_covers_every_setting() -> None:
    declared = {spec.field for spec in config._SETTING_FIELDS}
    for spec in config._SETTING_FIELDS:
        declared.update(spec.mirror)
    assert declared == {field.name for field in fields(Settings)}


def test_model_options_cover_openrouter_and_local_without_demo() -> None:
    from interview_practice.config import (
        apply_model_selection,
        model_options,
        selection_for_settings,
    )

    options = model_options(["qwen3.6-35b-262k-q8"], configured_local_model="")
    assert all(option.key != "demo" for option in options)
    assert options[0].provider == "openrouter"
    assert any(option.provider == "openrouter" for option in options)
    assert any(option.key == "local:qwen3.6-35b-262k-q8" for option in options)
    selected = next(option for option in options if option.provider == "local")
    settings = apply_model_selection(Settings(provider="demo"), selected)
    assert settings.provider == "local"
    assert settings.local_model == "qwen3.6-35b-262k-q8"
    assert selection_for_settings(settings) == "local:qwen3.6-35b-262k-q8"

    demo_options = model_options(
        ["qwen3.6-35b-262k-q8"],
        configured_local_model="",
        include_demo=True,
    )
    assert demo_options[0].key == "demo"
    assert model_options(include_demo=True)[0].provider == "demo"


def test_model_selection_is_explicit() -> None:
    from interview_practice.config import ModelSelection, apply_model_selection

    settings = apply_model_selection(
        Settings(provider="local", local_model="old"),
        ModelSelection(
            key="openrouter:openai/gpt-6-luna",
            label="OpenRouter - openai/gpt-6-luna",
            provider="openrouter",
            model="openai/gpt-6-luna",
        ),
    )
    assert settings.provider == "openrouter"
    assert settings.model == "openai/gpt-6-luna"
    assert settings.local_model == ""
