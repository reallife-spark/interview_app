# Mission: Pass the Sprint 1 project review

## Why

The learner has a project review with their STL. Use the date and time they confirm.
They need to explain the design choices behind the Interview Practice Coach,
demo it live, and defend the guardrail behaviour under questioning — not merely
show that the app runs.

## Success looks like

- Explain zero-shot, role/persona, few-shot, chain-of-thought, JSON schema and prompt chaining, and say why JSON schema is the default.
- Explain temperature, top-p, hard output cap and reasoning effort, including what the cap does *not* do.
- Run `scripts/compare_settings.py --demo` and interpret the five rows without overclaiming what the script measures.
- Describe the difference between system, user and assistant roles, and the two structured JSON output shapes.
- Demo an off-topic request and a prompt injection, and explain what the defensive prompt, delimiters and canary do.
- Name the app's limitations and two concrete improvements when asked.

## Constraints

- Review is imminent; prefer short, high-yield lessons over comprehensive coverage.
- Local live calls need `OPENROUTER_API_KEY`; the project `.env` is absent. Offline demos are the safe default.
- Teaching sessions must not change app code or existing project docs.
- External link capture is suspended by owner decision; use captured primary sources and record gaps instead of guessing URLs.

## Out of scope

- Sprint 2 depth: LangChain internals, RAG architecture and vector databases beyond answering a review question.
- Deployment work, new app features and cost optimisation beyond explaining existing controls.
- Re-litigating whether the project was submitted; that remains user-gated and is recorded in `docs/reports/COURSE_COMPLIANCE.md`.
