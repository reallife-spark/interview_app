# Interview Practice Coach

A single-page Streamlit app for AI-engineering interview preparation. It
generates role-specific questions, evaluates written answers, and provides a
multi-turn coaching conversation. It uses OpenRouter by default and can call an
OpenAI-compatible gateway for open-source models.

**Public app:** <https://interviewap-nbsnftcgrwj7yjcm2h658m.streamlit.app/>.
It was smoke-tested in OpenRouter mode on 2026-11-17; observed checks and their
dates are in [`docs/reports/VERIFICATION.md`](docs/reports/VERIFICATION.md).
No key is in the repository.

## What it does

- Three surfaces: **Prepare**, **Practice** and **Coach**.
- Six selectable system-prompt techniques and structured `QuestionSet` /
  `AnswerEvaluation` outputs.
- Defensive prompts plus input/output guardrails for off-topic requests and
  prompt injection; a per-session canary detects instruction leakage.
- Job-description tailoring with a bounded hybrid RAG-lite path.
- A model chooser, live catalog pricing, last-call usage, session caps and a
  typed settings model shared by `.env`, environment variables and secrets.
- Optional Chroma question memory, optional LangChain runtime, opt-in LLM judge,
  an offline prompt-comparison harness and an Excel red-team report.
- Backend-only image generation; it is not exposed in the UI.

## Modes

| Mode | Network | Key | Use |
|---|---|---|---|
| **OpenRouter** | Yes | `OPENROUTER_API_KEY` | Normal/public path and live model calls |
| **agx64 (local provider)** | Configured gateway | Gateway token | Open-source model path through an OpenAI-compatible endpoint |
| **Demo** | None | None | Developer-only deterministic fixtures, enabled with `PROVIDER=demo` |

Without an OpenRouter key or explicit `PROVIDER=demo`, the app reports the
missing key instead of silently running the demo fixtures. There is no silent
fallback between providers because a job description can be private.

## Model chooser

The unified selector offers:

- the three course-allowed OpenRouter models (`openai/gpt-6-luna` by default,
  `anthropic/claude-sonnet-5.5`, `openai/gpt-6.1-sol`);
- every `agx64` model discovered from the gateway's `/v1/models` endpoint, plus
  a configured `LOCAL_MODEL` when discovery has not returned it;
- a Demo option only when `PROVIDER=demo` is set.

Sampling sliders are disabled with an explanation when the catalog explicitly
says the selected model does not support that parameter.

## Quick start

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
# add OPENROUTER_API_KEY to .env for live calls
streamlit run app.py
```

`./scripts/check.sh` runs pytest, Ruff, the import linter and both link checks.
Offline demonstrations need no key:

```bash
python scripts/evaluate_prompts.py --demo
python scripts/red_team_prompts.py --demo
python scripts/compare_settings.py --demo
python scripts/jailbreak_report.py --demo
```

## Architecture

```mermaid
flowchart TD
    App["app.py"] --> UI["interview_practice.ui"]
    UI --> Engine["InterviewEngine"]
    Engine --> Providers["providers"]
    Engine --> Prompts["prompts"]
    Engine --> Guardrails["guardrails"]
    Engine --> Tailoring["tailoring"]
    Engine --> Retrieval["retrieval"]
    Engine --> Session["session"]
    Engine --> Reports["reports"]
```

`app.py` renders `interview_practice.ui`, which calls a Streamlit-independent
`InterviewEngine`. The engine composes providers, prompts, guardrails, tailoring,
session caps and optional artifacts. Package entry points are the only supported
imports; `_lib` modules are private. See
[`src/interview_practice/README.md`](src/interview_practice/README.md) for the
import gate and its proof.

## Limits

- The offline evaluation is a fixture, not a live model-quality result.
- Question memory and LangChain are optional; native OpenRouter remains default.
- Image generation and the LLM judge are backend features with mocked tests; no
  live quality claim is made.
- Guardrails are rule-based and can miss paraphrased attacks.
- A public deployment needs its own key and spend cap; none is provided here.
- No screenshot was captured in a terminal-only environment.

## Documentation

Start at [`docs/INDEX.md`](docs/INDEX.md). The user manual and five-minute demo
are under `docs/user/`, design references under `docs/reference/`, dated reports
and evidence under `docs/reports/`, and the private handoff under `docs/internal/`.
Course-brief explanations that used to live outside this repository were removed
rather than linked; the reports above carry the same mapping.

## License

MIT. See [`LICENSE`](LICENSE).
