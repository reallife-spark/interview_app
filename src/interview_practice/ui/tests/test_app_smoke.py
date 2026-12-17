from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[4] / "app.py"


def _button(at: AppTest, key: str):
    for button in at.button:
        if button.key == key:
            return button
    raise AssertionError(f"button not found: {key}")


def _demo_app(monkeypatch) -> AppTest:
    monkeypatch.setenv("PROVIDER", "demo")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    return at


def _openrouter_app(monkeypatch) -> AppTest:
    monkeypatch.setenv("PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(
        "interview_practice.ui._lib.layout._ensure_catalog",
        lambda *_: None,
    )
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    return at


def test_image_controls_are_absent_in_openrouter_mode(monkeypatch) -> None:
    monkeypatch.setenv("ENABLE_IMAGE_GENERATION", "true")
    at = _openrouter_app(monkeypatch)
    assert not any(item.key == "image_generation" for item in at.toggle)
    assert not any(item.key == "generate_image" for item in at.button)
    assert not any(item.key == "image_prompt" for item in at.text_input)


def test_app_renders_in_demo_mode(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    assert at.title[0].value == "Interview Practice Coach"
    assert len(at.tabs) == 3
    assert any(item.value == "demo" for item in at.selectbox)


def test_demo_option_follows_typed_dotenv_setting(monkeypatch) -> None:
    monkeypatch.setattr(
        "interview_practice.config._dotenv_values", lambda: {"PROVIDER": "demo"}
    )
    monkeypatch.delenv("PROVIDER", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    selector = next(item for item in at.selectbox if item.key == "model_selection")
    assert any(value.startswith("Demo -") for value in selector.options)


def test_app_header_does_not_show_course_caption(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    assert all("Turing College Sprint 1" not in caption.value for caption in at.caption)


def test_model_selector_is_visible(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    selector = next(item for item in at.selectbox if item.key == "model_selection")
    assert any(value.startswith("Demo -") for value in selector.options)
    assert any(value.startswith("OpenRouter -") for value in selector.options)


def test_model_selector_excludes_demo_in_openrouter_mode(monkeypatch) -> None:
    at = _openrouter_app(monkeypatch)
    selector = next(item for item in at.selectbox if item.key == "model_selection")
    assert not any(value.startswith("Demo -") for value in selector.options)
    assert any(value.startswith("OpenRouter -") for value in selector.options)


def test_sampling_sliders_disable_when_the_model_lacks_support(monkeypatch) -> None:
    from interview_practice.cost import ModelCatalog, ModelInfo

    catalog = ModelCatalog(
        models={
            "openai/gpt-6-luna": ModelInfo(
                id="openai/gpt-6-luna",
                supported_parameters=("max_tokens", "response_format"),
            )
        }
    )

    def fake_ensure(engine, settings) -> None:
        import streamlit as st

        st.session_state["catalog"] = catalog

    monkeypatch.setenv("PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(
        "interview_practice.ui._lib.layout._ensure_catalog", fake_ensure
    )
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    temperature = next(item for item in at.slider if item.key == "temperature")
    top_p = next(item for item in at.slider if item.key == "top_p")
    assert temperature.disabled
    assert top_p.disabled
    assert any(
        "does not support" in caption.value.lower()
        for caption in at.sidebar.caption
    )


def test_sampling_sliders_stay_enabled_for_supported_model(monkeypatch) -> None:
    from interview_practice.cost import ModelCatalog, ModelInfo

    catalog = ModelCatalog(
        models={
            "openai/gpt-6-luna": ModelInfo(
                id="openai/gpt-6-luna",
                supported_parameters=("temperature", "top_p", "max_tokens"),
            )
        }
    )

    def fake_ensure(engine, settings) -> None:
        import streamlit as st

        st.session_state["catalog"] = catalog

    monkeypatch.setenv("PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(
        "interview_practice.ui._lib.layout._ensure_catalog", fake_ensure
    )
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert not next(item for item in at.slider if item.key == "temperature").disabled
    assert not next(item for item in at.slider if item.key == "top_p").disabled


def test_local_model_option_can_be_selected(monkeypatch) -> None:
    monkeypatch.setenv("PROVIDER", "demo")
    monkeypatch.setenv("LOCAL_MODEL", "qwen3.6-35b-262k-q8")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    selector = next(item for item in at.selectbox if item.key == "model_selection")
    assert any(value.startswith("agx64 - ") for value in selector.options)
    selector.select("local:qwen3.6-35b-262k-q8").run()
    assert not at.exception
    assert any(
        "agx64 gateway" in caption.value for caption in at.sidebar.caption
    )


def test_discover_local_models_without_configured_model(monkeypatch) -> None:
    monkeypatch.setenv("PROVIDER", "demo")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("LOCAL_MODEL", raising=False)
    monkeypatch.setattr(
        "interview_practice.ui._lib.layout.discover_local_models",
        lambda settings: ["qwen3-vl-4b-65k:latest"],
    )
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    button = _button(at, "discover_local_models")
    button.click().run()
    assert not at.exception
    selector = next(item for item in at.selectbox if item.key == "model_selection")
    assert "agx64 - qwen3-vl-4b-65k:latest" in selector.options


def test_persona_selector_is_visible(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    assert any(item.key == "interviewer_persona" for item in at.selectbox)


def test_prepare_tab_passes_cv_to_generate_questions(monkeypatch) -> None:
    from interview_practice.engine import InterviewEngine

    captured: dict[str, str] = {}
    original = InterviewEngine.generate_questions

    def spy(self, **kwargs):
        captured["cv_text"] = kwargs.get("cv_text", "")
        return original(self, **kwargs)

    monkeypatch.setattr(InterviewEngine, "generate_questions", spy)
    at = _demo_app(monkeypatch)
    cv = next(item for item in at.text_area if item.key == "cv_text_input")
    cv.set_value("Built RAG systems").run()
    _button(at, "generate").click().run()
    assert not at.exception
    assert captured["cv_text"] == "Built RAG systems"


def test_generate_questions_in_demo_mode(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    _button(at, "generate").click().run()
    assert not at.exception
    result = at.session_state["q_result"]
    assert result.question_set.questions
    assert "q1" in result.question_set.questions[0].id


def test_hard_output_cap_warns_when_low(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    slider = next(item for item in at.slider if item.key == "max_tokens")
    assert slider.label == "Hard output cap"
    slider.set_value(100).run()
    assert any("may truncate" in warning.value for warning in at.warning)


def test_clear_session_resets_demo_state(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    _button(at, "generate").click().run()
    assert at.session_state["q_result"] is not None
    _button(at, "clear").click().run()
    assert "q_result" not in at.session_state


def test_coach_sends_chat_message_end_to_end(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    at.chat_input[0].set_value("Give me one study tip.").run()
    assert not at.exception
    messages = at.session_state["session"].messages
    assert [(message.role, message.content) for message in messages] == [
        ("user", "Give me one study tip."),
        ("assistant", messages[1].content),
    ]
    assert messages[1].content.strip()


def test_coach_without_streaming_calls_chat(monkeypatch) -> None:
    from interview_practice.engine import InterviewEngine

    calls = {"chat": 0, "stream": 0}
    original_chat = InterviewEngine.chat
    original_stream = InterviewEngine.stream_chat

    def spy_chat(self, **kwargs):
        calls["chat"] += 1
        return original_chat(self, **kwargs)

    def spy_stream(self, **kwargs):
        calls["stream"] += 1
        yield from original_stream(self, **kwargs)

    monkeypatch.setattr(InterviewEngine, "chat", spy_chat)
    monkeypatch.setattr(InterviewEngine, "stream_chat", spy_stream)
    at = _demo_app(monkeypatch)
    assert not _toggle(at, "enable_streaming").value
    at.chat_input[0].set_value("Give me one study tip.").run()
    assert not at.exception
    assert calls == {"chat": 1, "stream": 0}


def test_coach_with_streaming_uses_stream_chat(monkeypatch) -> None:
    from interview_practice.engine import InterviewEngine

    calls = {"chat": 0, "stream": 0}
    original_chat = InterviewEngine.chat
    original_stream = InterviewEngine.stream_chat

    def spy_chat(self, **kwargs):
        calls["chat"] += 1
        return original_chat(self, **kwargs)

    def spy_stream(self, **kwargs):
        calls["stream"] += 1
        yield from original_stream(self, **kwargs)

    monkeypatch.setattr(InterviewEngine, "chat", spy_chat)
    monkeypatch.setattr(InterviewEngine, "stream_chat", spy_stream)
    at = _demo_app(monkeypatch)
    _toggle(at, "enable_streaming").set_value(True).run()
    at.chat_input[0].set_value("Give me one study tip.").run()
    assert not at.exception
    assert calls == {"chat": 0, "stream": 1}
    messages = at.session_state["session"].messages
    assert [message.role for message in messages] == ["user", "assistant"]
    assert messages[1].content.strip()


def test_global_rate_limit_survives_clear_session(monkeypatch) -> None:
    monkeypatch.setenv("PROVIDER", "demo")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("GLOBAL_RATE_PER_MINUTE", "1")
    monkeypatch.setenv("MAX_CALLS", "5")
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception

    _button(at, "generate").click().run()
    assert not at.exception
    assert at.session_state["q_result"] is not None

    _button(at, "generate").click().run()
    assert any("rate limit" in error.value.lower() for error in at.error)

    _button(at, "clear").click().run()
    _button(at, "generate").click().run()
    assert any("rate limit" in error.value.lower() for error in at.error)


def _text_area(at: AppTest, key: str):
    for area in at.text_area:
        if area.key == key:
            return area
    raise AssertionError(f"text area not found: {key}")


def _toggle(at: AppTest, key: str):
    for toggle in at.toggle:
        if toggle.key == key:
            return toggle
    raise AssertionError(f"toggle not found: {key}")


def _answered_evaluation(at: AppTest) -> None:
    _button(at, "generate").click().run()
    _text_area(at, "answer_input").input(
        "I would use a labelled set, retrieval recall, groundedness and a "
        "release gate."
    ).run()
    _button(at, "evaluate").click().run()
    assert not at.exception
    assert "e_result" in at.session_state


def test_llm_judge_action_runs_after_evaluation(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    _toggle(at, "llm_judge").set_value(True).run()
    _answered_evaluation(at)
    assert any(button.key == "run_judge" for button in at.button)

    _button(at, "run_judge").click().run()
    assert not at.exception
    result = at.session_state["judge_result"]
    assert 0 <= result.judge.score <= 100
    assert result.judge.criteria
    assert any("coaching heuristic" in caption.value.lower() for caption in at.caption)
    assert any("extra model call" in caption.value.lower() for caption in at.caption)


def test_llm_judge_disabled_shows_hint_and_makes_no_call(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    assert not _toggle(at, "llm_judge").value
    _answered_evaluation(at)
    assert not any(button.key == "run_judge" for button in at.button)
    assert "judge_result" not in at.session_state
    assert any(
        "enable the llm judge" in caption.value.lower() for caption in at.caption
    )


def test_practice_shows_full_question_and_short_selector(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    _button(at, "generate").click().run()
    question = at.session_state["q_result"].question_set.questions[0]
    selector = next(
        item for item in at.selectbox if item.key == "practice_question"
    )
    assert [option.split(" · ")[0] for option in selector.options] == [
        "q1",
        "q2",
        "q3",
    ]
    assert all(" · " in option for option in selector.options)
    assert any(question.question in markdown.value for markdown in at.markdown)


def test_practice_evaluation_in_demo_mode(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    _button(at, "generate").click().run()
    _text_area(at, "answer_input").input(
        "I would use a labelled set, retrieval recall, groundedness and a "
        "release gate."
    ).run()
    _button(at, "evaluate").click().run()
    assert not at.exception
    result = at.session_state["e_result"]
    assert 0 <= result.evaluation.score <= 100
    assert result.evaluation.improved_answer


def test_generate_rubric_in_demo_mode(monkeypatch) -> None:
    at = _demo_app(monkeypatch)
    _button(at, "generate_rubric").click().run()
    assert not at.exception
    result = at.session_state["rubric_result"]
    assert len(result.rubric.criteria) == 4
    assert sum(item.weight for item in result.rubric.criteria) == 100
