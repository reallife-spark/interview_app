"""Application service that composes providers, prompts, guardrails and caps."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, TypeVar

from interview_practice.config import Settings
from interview_practice.cost import (
    CatalogError,
    ModelCatalog,
    ModelInfo,
    default_catalog,
    estimate_cost,
    fetch_model_catalog,
)
from interview_practice.guardrails import GuardrailPipeline, GuardrailResult
from interview_practice.messages import ChatMessage
from interview_practice.prompts import (
    DEFAULT_PERSONA,
    DEFAULT_TECHNIQUE,
    PromptLibrary,
    SystemPromptIntegrityError,
    validate_system_messages,
)
from interview_practice.prompts.schemas import (
    ANSWER_EVALUATION_JSON_SCHEMA,
    INTERVIEW_RUBRIC_JSON_SCHEMA,
    JUDGE_SCORE_JSON_SCHEMA,
    QUESTION_SET_JSON_SCHEMA,
    AnswerEvaluation,
    InterviewRubric,
    JudgeScore,
    QuestionSet,
    SchemaError,
    parse_json_object,
    validate_answer_evaluation,
    validate_interview_rubric,
    validate_judge_score,
    validate_question_set,
)
from interview_practice.providers import build_provider
from interview_practice.providers.base import (
    Completion,
    CompletionRequest,
    Provider,
    ProviderError,
)
from interview_practice.retrieval import MemoryUnavailable, QuestionMemory
from interview_practice.session import GlobalBudget, SessionState, process_budget
from interview_practice.tailoring import build_tailored_context
from interview_practice.usage import CallUsage

T = TypeVar("T")


class EngineError(RuntimeError):
    """A user-facing error with no secret or raw provider payload."""


MAX_ROLE_CHARS = 120
MAX_QUESTION_CHARS = 500
MAX_ANSWER_CHARS = 4000
MAX_CHAT_CHARS = 4000


@dataclass(frozen=True, slots=True)
class QuestionGenerationResult:
    question_set: QuestionSet
    warnings: tuple[str, ...]
    notice: str
    technique: str
    usage: CallUsage
    usages: tuple[CallUsage, ...] = ()
    total_cost_usd: float | None = None


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    evaluation: AnswerEvaluation
    warnings: tuple[str, ...]
    technique: str
    usage: CallUsage


@dataclass(frozen=True, slots=True)
class JudgeResult:
    judge: JudgeScore
    warnings: tuple[str, ...]
    usage: CallUsage


@dataclass(frozen=True, slots=True)
class RubricResult:
    rubric: InterviewRubric
    warnings: tuple[str, ...]
    usage: CallUsage


@dataclass(frozen=True, slots=True)
class ChatResult:
    reply: str
    warnings: tuple[str, ...]
    technique: str
    persona: str
    usage: CallUsage


class InterviewEngine:
    def __init__(
        self,
        settings: Settings,
        *,
        provider: Provider | None = None,
        session: SessionState | None = None,
        catalog: ModelCatalog | None = None,
        global_budget: GlobalBudget | None = None,
    ) -> None:
        try:
            settings.validate()
        except ValueError as exc:
            raise EngineError(str(exc)) from exc
        self.settings = settings
        try:
            self.provider = provider or build_provider(settings)
        except ProviderError as exc:
            raise EngineError(str(exc)) from exc
        self.session = session or SessionState()
        self.catalog = catalog or default_catalog()
        self.global_budget = global_budget or process_budget(settings)
        self.prompts = PromptLibrary()
        self._question_memory: QuestionMemory | None = None
        self.guardrails = GuardrailPipeline(
            max_input_chars=settings.max_input_chars,
            max_output_chars=max(12_000, settings.max_output_tokens * 8),
            strict=settings.strict_safety,
        )

    def refresh_catalog(self) -> bool:
        if self.settings.provider != "openrouter":
            return False
        try:
            self.catalog = fetch_model_catalog(
                api_key=self.settings.openrouter_api_key
            )
        except CatalogError:
            return False
        return True

    def list_models(self) -> list[str]:
        try:
            return self.provider.list_models()
        except ProviderError as exc:
            raise EngineError(str(exc)) from exc

    def generate_questions(
        self,
        *,
        role: str,
        job_description: str,
        difficulty: str = "medium",
        count: int = 5,
        technique: str = DEFAULT_TECHNIQUE,
        cv_text: str = "",
    ) -> QuestionGenerationResult:
        role = role.strip() or "AI engineer"
        self._check_length(role, "role", MAX_ROLE_CHARS)
        difficulty = difficulty.strip().lower()
        if difficulty not in {"easy", "medium", "hard"}:
            raise EngineError("Difficulty must be easy, medium, or hard.")
        if not 1 <= count <= 8:
            raise EngineError("Question count must be between 1 and 8.")

        warnings: list[str] = []
        self._extend_unique(warnings, self._check_input(role, "role"))
        if job_description.strip():
            self._extend_unique(
                warnings, self._check_input(job_description, "job description")
            )

        cv_text = cv_text.strip()[: self.settings.max_cv_chars]
        if cv_text:
            self._extend_unique(warnings, self._check_input(cv_text, "CV"))

        query = f"{role} {difficulty} {job_description[:2000]} {cv_text[:500]}"
        context = build_tailored_context(
            job_description,
            query=query,
            enable_lexical_rag=self.settings.enable_lexical_rag,
            max_chars=self.settings.max_input_chars,
        )
        if context.text:
            self._extend_unique(
                warnings, self._check_input(context.text, "job description")
            )

        usages: list[CallUsage] = []
        requirements = ""
        if technique == "chained":
            first_messages = self.prompts.chain_stage_one(
                role=role,
                job_description=context.text,
                canary=self.session.canary,
                domain=self.settings.domain_profile,
                style=self.settings.response_style,
                cv_text=cv_text,
                max_cv_chars=self.settings.max_cv_chars,
            )
            first_completion, first_usage = self._call(
                self.prompts.with_budget(
                    first_messages, self._effective_max_tokens()
                )
            )
            self._add_notice(first_completion, warnings)
            usages.append(first_usage)
            first_guard = self._check_output(first_completion.text)
            warnings.extend(first_guard.warnings)
            requirements = first_guard.text

        messages = self.prompts.with_budget(
            self.prompts.question_set(
                technique,
                role=role,
                job_description=context.text,
                difficulty=difficulty,
                count=count,
                canary=self.session.canary,
                requirements=requirements,
                domain=self.settings.domain_profile,
                style=self.settings.response_style,
                cv_text=cv_text,
                max_cv_chars=self.settings.max_cv_chars,
            ),
            self._effective_max_tokens(),
        )
        question_set, _, usage = self._call_validated(
            messages=messages,
            name="question_set",
            schema=QUESTION_SET_JSON_SCHEMA,
            parser=lambda text: validate_question_set(parse_json_object(text)),
            label="question set",
            repair_keys=(
                "Use exactly these keys: role, questions. Each question needs "
                "id, category, difficulty, question, why and answer_points."
            ),
            warnings=warnings,
            usages=usages,
        )
        if self.settings.enable_question_memory:
            model = self._active_model()
            try:
                memory = self._get_memory()
                duplicate = any(
                    memory.has_near_duplicate(
                        question.question,
                        provider=self.settings.provider,
                        model=model,
                    )
                    for question in question_set.questions
                )
                if duplicate:
                    warnings.append(
                        "Near-duplicate question detected; regenerated once."
                    )
                    retry_messages = self.prompts.with_budget(
                        self.prompts.question_set(
                            technique,
                            role=role,
                            job_description=context.text,
                            difficulty=difficulty,
                            count=count,
                            canary=self.session.canary,
                            requirements=(
                                requirements
                                + "\nAvoid questions close to earlier questions."
                            ),
                            domain=self.settings.domain_profile,
                            style=self.settings.response_style,
                            cv_text=cv_text,
                            max_cv_chars=self.settings.max_cv_chars,
                        ),
                        self._effective_max_tokens(),
                    )
                    retry_completion, retry_usage = self._call(
                        retry_messages,
                        response_format=self._response_format_for(
                            name="question_set", schema=QUESTION_SET_JSON_SCHEMA
                        ),
                    )
                    self._add_notice(retry_completion, warnings)
                    usages.append(retry_usage)
                    retry_guard = self._check_output(retry_completion.text)
                    self._extend_unique(warnings, retry_guard.warnings)
                    try:
                        question_set = validate_question_set(
                            parse_json_object(retry_guard.text)
                        )
                    except SchemaError as retry_exc:
                        if self._is_truncated(retry_completion):
                            raise EngineError(
                                self._truncation_message("question set")
                            ) from retry_exc
                        raise EngineError(
                            "The model returned an invalid question-set JSON "
                            f"object: {retry_exc}. Try again or switch prompt "
                            "technique."
                        ) from retry_exc
                memory.add_questions(
                    question_set.questions,
                    provider=self.settings.provider,
                    model=model,
                )
            except MemoryUnavailable:
                self._extend_unique(
                    warnings,
                    (
                        "Question memory unavailable; duplicate check skipped.",
                    ),
                )
            except SchemaError as exc:
                raise EngineError(
                    "Question memory could not be updated."
                ) from exc
        return QuestionGenerationResult(
            question_set=question_set,
            warnings=tuple(warnings),
            notice=context.notice,
            technique=technique,
            usage=usage,
            usages=tuple(usages),
            total_cost_usd=_total_cost(usages),
        )

    def evaluate_answer(
        self,
        *,
        question: str,
        answer: str,
        job_description: str = "",
        technique: str = DEFAULT_TECHNIQUE,
    ) -> EvaluationResult:
        question = question.strip()
        answer = answer.strip()
        if not question:
            raise EngineError("Choose or write a question first.")
        if not answer:
            raise EngineError("Write an answer before requesting feedback.")
        self._check_length(question, "question", MAX_QUESTION_CHARS)
        self._check_length(answer, "answer", MAX_ANSWER_CHARS)

        warnings: list[str] = []
        self._extend_unique(warnings, self._check_input(question, "question"))
        self._extend_unique(warnings, self._check_input(answer, "answer"))
        if job_description.strip():
            self._extend_unique(
                warnings, self._check_input(job_description, "job description")
            )

        messages = self.prompts.with_budget(
            self.prompts.answer_evaluation(
                technique,
                question=question,
                answer=answer,
                job_description=job_description,
                canary=self.session.canary,
                domain=self.settings.domain_profile,
                style=self.settings.response_style,
            ),
            self._effective_max_tokens(),
        )
        evaluation, _, usage = self._call_validated(
            messages=messages,
            name="answer_evaluation",
            schema=ANSWER_EVALUATION_JSON_SCHEMA,
            parser=lambda text: validate_answer_evaluation(parse_json_object(text)),
            label="evaluation",
            repair_keys=(
                "Use exactly these keys: score, summary, strengths, gaps, "
                "improved_answer, next_steps. score must be an integer from 0 "
                "to 100. Empty list values are allowed."
            ),
            warnings=warnings,
        )
        self.session.last_question = question
        self.session.last_answer = answer
        return EvaluationResult(
            evaluation=evaluation,
            warnings=tuple(warnings),
            technique=technique,
            usage=usage,
        )

    def generate_rubric(
        self,
        *,
        role: str,
        job_description: str = "",
    ) -> RubricResult:
        role = role.strip() or "AI engineer"
        self._check_length(role, "role", MAX_ROLE_CHARS)
        warnings: list[str] = []
        if job_description.strip():
            self._extend_unique(
                warnings, self._check_input(job_description, "job description")
            )
        messages = self.prompts.with_budget(
            self.prompts.rubric(
                role=role,
                job_description=job_description,
                canary=self.session.canary,
                domain=self.settings.domain_profile,
                style=self.settings.response_style,
            ),
            self._effective_max_tokens(),
        )
        rubric, _, usage = self._call_validated(
            messages=messages,
            name="interview_rubric",
            schema=INTERVIEW_RUBRIC_JSON_SCHEMA,
            parser=lambda text: self._parse_rubric(text, role),
            label="rubric",
            repair_keys=(
                "Use exactly these keys: role, criteria. Each criterion needs "
                "key, label, weight and descriptors. key must be one of: "
                "technical_depth, problem_solving, communication, role_fit, "
                "collaboration, ownership. Weights must be integers and total "
                "exactly 100."
            ),
            warnings=warnings,
        )
        return RubricResult(rubric=rubric, warnings=tuple(warnings), usage=usage)

    def _parse_rubric(self, text: str, role: str) -> InterviewRubric:
        payload = parse_json_object(text)
        return validate_interview_rubric(payload, default_role=role)

    def _is_truncated(self, completion: Completion) -> bool:
        return completion.finish_reason in {"length", "max_tokens"}

    def _effective_max_tokens(self) -> int:
        return min(self.settings.max_tokens, self.settings.max_output_tokens)

    def _truncation_message(self, label: str) -> str:
        return (
            f"The {label} output was truncated at the "
            f"{self._effective_max_tokens()}-token output cap before it was "
            "complete. Raise Max output tokens or reduce the requested detail."
        )

    def judge_answer(
        self,
        *,
        question: str,
        answer: str,
        evaluation: AnswerEvaluation,
    ) -> JudgeResult:
        if not self.settings.enable_llm_judge:
            raise EngineError("Enable the LLM judge in settings first.")
        question = question.strip()
        answer = answer.strip()
        if not question or not answer:
            raise EngineError("Question and answer are required for the judge.")
        messages = self.prompts.with_budget(
            self.prompts.judge(
                question=question,
                answer=answer,
                evaluation_json=json.dumps(evaluation.to_dict()),
                canary=self.session.canary,
                domain=self.settings.domain_profile,
                style=self.settings.response_style,
            ),
            self._effective_max_tokens(),
        )
        warnings: list[str] = []
        judge, _, usage = self._call_validated(
            messages=messages,
            name="judge_score",
            schema=JUDGE_SCORE_JSON_SCHEMA,
            parser=lambda text: validate_judge_score(parse_json_object(text)),
            label="judge",
            repair_keys=(
                "Use exactly these keys: score, verdict, criteria, rationale. "
                "Each criterion needs name, score and rationale. Scores must be "
                "integers from 0 to 100 and there must be at least two criteria."
            ),
            warnings=warnings,
        )
        return JudgeResult(
            judge=judge,
            warnings=tuple(warnings),
            usage=usage,
        )

    def chat(
        self,
        *,
        user_message: str,
        history: list[ChatMessage],
        job_description: str = "",
        technique: str = DEFAULT_TECHNIQUE,
        persona: str = DEFAULT_PERSONA,
        current_question: str = "",
        current_evaluation: str = "",
    ) -> ChatResult:
        user_message = user_message.strip()
        if not user_message:
            raise EngineError("Write a message first.")
        self._check_length(user_message, "chat message", MAX_CHAT_CHARS)
        warnings = list(self._check_input(user_message, "chat message"))
        if job_description.strip():
            self._extend_unique(
                warnings, self._check_input(job_description, "job description")
            )
        completion, usage = self._call(
            self.prompts.chat(
                technique,
                history=history,
                user_message=user_message,
                job_description=job_description,
                canary=self.session.canary,
                persona=persona,
                current_question=current_question,
                current_evaluation=current_evaluation,
                domain=self.settings.domain_profile,
                style=self.settings.response_style,
            )
        )
        self._add_notice(completion, warnings)
        guarded = self._check_output(completion.text)
        warnings.extend(guarded.warnings)
        if self._is_truncated(completion):
            self._extend_unique(
                warnings,
                ("The reply hit the output cap and may be truncated.",),
            )
        return ChatResult(
            reply=guarded.text,
            warnings=tuple(warnings),
            technique=technique,
            persona=persona,
            usage=usage,
        )

    def stream_chat(
        self,
        *,
        user_message: str,
        history: list[ChatMessage],
        job_description: str = "",
        technique: str = DEFAULT_TECHNIQUE,
        persona: str = DEFAULT_PERSONA,
        current_question: str = "",
        current_evaluation: str = "",
        on_done: Callable[[ChatResult], None] | None = None,
    ) -> Iterator[str]:
        """Yield redacted deltas, then record one guarded, budgeted reply.

        Per-chunk redaction protects the UI; the full raw text is guarded before
        the caller stores it in session history, matching ``chat`` where the UI
        owns history. A stream without usage is counted at zero cost with a
        warning instead of blocking the reply.
        """
        user_message = user_message.strip()
        if not user_message:
            raise EngineError("Write a message first.")
        self._check_length(user_message, "chat message", MAX_CHAT_CHARS)
        warnings = list(self._check_input(user_message, "chat message"))
        if job_description.strip():
            self._extend_unique(
                warnings, self._check_input(job_description, "job description")
            )
        messages = self.prompts.chat(
            technique,
            history=history,
            user_message=user_message,
            job_description=job_description,
            canary=self.session.canary,
            persona=persona,
            current_question=current_question,
            current_evaluation=current_evaluation,
            domain=self.settings.domain_profile,
            style=self.settings.response_style,
        )
        try:
            self.session.can_call(self.settings)
            self.global_budget.acquire()
        except RuntimeError as exc:
            raise EngineError(str(exc)) from exc
        request, model_info = self._build_request(messages)
        try:
            validate_system_messages(messages, self.session.canary)
        except SystemPromptIntegrityError as exc:
            raise EngineError("System prompt integrity check failed.") from exc

        raw_parts: list[str] = []
        completion: Completion | None = None
        try:
            for event in self.provider.stream(request):
                if event.delta:
                    raw_parts.append(event.delta)
                    yield self._redact_chunk(event.delta)
                if event.completion is not None:
                    completion = event.completion
        except ProviderError as exc:
            self._record_attempt(
                model=request.model, provider=self.settings.provider
            )
            raise EngineError(str(exc)) from exc

        raw_text = "".join(raw_parts)
        if not raw_text.strip():
            raise EngineError("The streamed reply was empty.")
        guarded = self._check_output(raw_text)
        warnings.extend(guarded.warnings)
        if completion is not None:
            self._add_notice(completion, warnings)

        if completion is None or (
            completion.prompt_tokens == 0 and completion.completion_tokens == 0
        ):
            completion = Completion(
                text=raw_text,
                model=request.model,
                provider=self.settings.provider,
                latency_ms=0,
            )
            self._extend_unique(
                warnings,
                ("Streamed reply was unmetered; counted with zero cost.",),
            )
        usage = self._usage_for(completion, model_info)
        self.session.record(usage)
        self.global_budget.record(usage)
        result = ChatResult(
            reply=guarded.text,
            warnings=tuple(warnings),
            technique=technique,
            persona=persona,
            usage=usage,
        )
        if on_done is not None:
            on_done(result)

    def _active_model(self) -> str:
        if self.settings.provider == "demo":
            return "demo/interview-coach"
        if self.settings.provider == "local":
            return self.settings.local_model
        return self.settings.model

    def _sampling_value(
        self, parameter: str, value: float, model_info: ModelInfo | None
    ) -> float | None:
        """Drop a sampling parameter only when the catalog says it is unsupported.

        An unknown model or an empty capability list keeps the old behaviour so
        a catalog outage cannot silently change how requests are sent.
        """
        if self.settings.provider != "openrouter":
            return value
        if model_info is None or not model_info.supported_parameters:
            return value
        return value if model_info.supports(parameter) else None

    def structured_output_mode(self) -> str:
        """Report the response-format mode the active model supports."""
        info = self.catalog.get(self._active_model())
        if info is None:
            return "none"
        if info.supports_structured_outputs:
            return "json_schema"
        if info.supports_json_mode:
            return "json_object"
        return "none"

    def _response_format_for(
        self,
        *,
        name: str,
        schema: dict[str, Any],
    ) -> dict[str, Any] | None:
        mode = self.structured_output_mode()
        if mode == "json_schema":
            return {
                "type": "json_schema",
                "json_schema": {"name": name, "strict": True, "schema": schema},
            }
        if mode == "json_object":
            return {"type": "json_object"}
        return None

    def _get_memory(self) -> QuestionMemory:
        if self._question_memory is None:
            self._question_memory = QuestionMemory(
                self.settings,
                meter=self._meter_embedding_call,
            )
        return self._question_memory

    def _meter_embedding_call(self) -> None:
        try:
            self.session.can_call(self.settings)
            self.global_budget.acquire()
        except RuntimeError as exc:
            raise EngineError(str(exc)) from exc
        provider = self.settings.provider
        model = (
            self.settings.embedding_model
            if provider == "openrouter"
            else self.settings.local_embedding_model
        )
        self._record_attempt(model=model, provider=provider)

    def _record_attempt(self, *, model: str, provider: str) -> None:
        usage = CallUsage(
            model=model,
            provider=provider,
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            cost_usd=None,
            cost_source="unavailable",
            latency_ms=0,
        )
        self.session.record(usage)
        self.global_budget.record(usage)

    def _call_validated(
        self,
        *,
        messages: list[ChatMessage],
        name: str,
        schema: dict[str, Any],
        parser: Callable[[str], T],
        label: str,
        repair_keys: str,
        warnings: list[str],
        usages: list[CallUsage] | None = None,
    ) -> tuple[T, Completion, CallUsage]:
        """Call the provider, validate the JSON, and repair once on failure.

        Every JSON-producing engine method uses this path so strict structured
        output, validation and single-repair behaviour stay consistent.
        """
        response_format = self._response_format_for(name=name, schema=schema)
        completion, usage = self._call(messages, response_format=response_format)
        if usages is not None:
            usages.append(usage)
        self._add_notice(completion, warnings)
        guarded = self._check_output(completion.text)
        self._extend_unique(warnings, guarded.warnings)
        try:
            value = parser(guarded.text)
        except SchemaError as exc:
            if self._is_truncated(completion):
                raise EngineError(self._truncation_message(label)) from exc
            first_error = str(exc)
        else:
            return value, completion, usage

        repair = ChatMessage(
            "user",
            f"The previous {label} did not match the schema: {first_error}. "
            f"Return one JSON object only. {repair_keys}",
        )
        repair_messages = [
            *messages[:-1],
            ChatMessage("user", messages[-1].content + "\n\n" + repair.content),
        ]
        completion, usage = self._call(
            repair_messages, response_format=response_format
        )
        if usages is not None:
            usages.append(usage)
        self._add_notice(completion, warnings)
        guarded = self._check_output(completion.text)
        self._extend_unique(warnings, guarded.warnings)
        try:
            value = parser(guarded.text)
        except SchemaError as retry_exc:
            if self._is_truncated(completion):
                raise EngineError(self._truncation_message(label)) from retry_exc
            raise EngineError(
                f"The {label} returned an invalid JSON object: {retry_exc}. "
                "Try again, raise Max output tokens, or switch models."
            ) from retry_exc
        self._extend_unique(
            warnings,
            (
                f"{label.capitalize()} required one schema repair: "
                f"{first_error}.",
            ),
        )
        return value, completion, usage

    def _build_request(
        self,
        messages: list[ChatMessage],
        response_format: dict[str, Any] | None = None,
    ) -> tuple[CompletionRequest, ModelInfo | None]:
        """Resolve the model, caps and catalog capabilities for one call."""
        if self.settings.provider == "demo":
            model = "demo/interview-coach"
        elif self.settings.provider == "local":
            model = self.settings.local_model
        else:
            model = self.settings.model
        model_info = self.catalog.get(model)
        supports_json = bool(
            model_info
            and (
                model_info.supports_json_mode
                or model_info.supports_structured_outputs
            )
        )
        supports_reasoning = bool(
            model_info and model_info.supports("reasoning")
        )
        max_tokens: int | None = (
            None
            if self.settings.provider == "local"
            and self.settings.local_uncapped_output
            else min(self.settings.max_tokens, self.settings.max_output_tokens)
        )
        request = CompletionRequest(
            messages=messages,
            model=model,
            temperature=self._sampling_value(
                "temperature", self.settings.temperature, model_info
            ),
            max_tokens=max_tokens,
            top_p=self._sampling_value("top_p", self.settings.top_p, model_info),
            reasoning_effort=(
                self.settings.reasoning_effort
                if self.settings.provider == "openrouter" and supports_reasoning
                else None
            ),
            response_format=response_format if supports_json else None,
        )
        return request, model_info

    def _usage_for(
        self,
        completion: Completion,
        model_info: ModelInfo | None = None,
    ) -> CallUsage:
        cost_info = self.catalog.get(completion.model) or model_info
        estimated = estimate_cost(
            completion.prompt_tokens,
            completion.completion_tokens,
            cost_info,
        )
        if completion.cost_usd is not None:
            cost = completion.cost_usd
            source = "provider"
        elif estimated is not None:
            cost = estimated
            source = "estimate"
        else:
            cost = None
            source = "unavailable"
        return CallUsage(
            model=completion.model,
            provider=completion.provider,
            prompt_tokens=completion.prompt_tokens,
            completion_tokens=completion.completion_tokens,
            total_tokens=completion.total_tokens,
            cost_usd=cost,
            cost_source=source,
            latency_ms=completion.latency_ms,
        )

    def _call(
        self,
        messages: list[ChatMessage],
        *,
        response_format: dict[str, Any] | None = None,
    ) -> tuple[Completion, CallUsage]:
        try:
            self.session.can_call(self.settings)
            self.global_budget.acquire()
        except RuntimeError as exc:
            raise EngineError(str(exc)) from exc
        request, model_info = self._build_request(messages, response_format)
        try:
            validate_system_messages(messages, self.session.canary)
        except SystemPromptIntegrityError as exc:
            raise EngineError("System prompt integrity check failed.") from exc
        try:
            completion = self.provider.complete(request)
        except ProviderError as exc:
            self._record_attempt(
                model=request.model, provider=self.settings.provider
            )
            raise EngineError(str(exc)) from exc
        usage = self._usage_for(completion, model_info)
        self.session.record(usage)
        self.global_budget.record(usage)
        return completion, usage

    def _redact_chunk(self, text: str) -> str:
        """Redact secrets and the canary before a delta reaches the UI."""
        return self.guardrails.check_output(text, canary=self.session.canary).text

    @staticmethod
    def _add_notice(completion: Completion, warnings: list[str]) -> None:
        if completion.notice and completion.notice not in warnings:
            warnings.append(completion.notice)

    @staticmethod
    def _check_length(text: str, label: str, limit: int) -> None:
        if len(text) > limit:
            raise EngineError(
                f"{label.capitalize()} must be at most {limit} characters."
            )

    def _check_input(self, text: str, label: str) -> tuple[str, ...]:
        result = self.guardrails.check_input(text)
        if not result.allowed:
            reason = result.blocked_reason or "unsafe input"
            raise EngineError(f"{label.capitalize()} blocked: {reason}")
        return result.warnings

    def _check_output(self, text: str) -> GuardrailResult:
        result = self.guardrails.check_output(text, canary=self.session.canary)
        if not result.allowed:
            raise EngineError(
                "The model output was blocked by the safety guard: "
                + (result.blocked_reason or "unsafe output")
            )
        return result

    @staticmethod
    def _extend_unique(target: list[str], values: tuple[str, ...]) -> None:
        for value in values:
            if value not in target:
                target.append(value)


def _total_cost(usages: list[CallUsage]) -> float | None:
    if not usages or any(usage.cost_usd is None for usage in usages):
        return None
    return sum(usage.cost_usd or 0.0 for usage in usages)
