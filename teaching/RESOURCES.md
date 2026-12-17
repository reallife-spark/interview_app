# Interview Practice App review — Resources

## Knowledge

- [Compliance map](../docs/reports/COURSE_COMPLIANCE.md)
  Requirement-to-evidence matrix, including the stale-deadline caveat and suspended link policy. Use for: finding the project artifact that backs a claim.
- [Developer settings reference](../docs/user/USER_MANUAL.md)
  Defaults and practical guidance for model, temperature, hard output cap, top-p, reasoning effort and caps. Use for: any settings question.
- [Settings comparison script](../scripts/compare_settings.py)
  Five deterministic combinations and the offline/live entry points. Use for: demonstration evidence; note the canary caveat below.
- [Prompt library](../docs/reference/PROMPTS.md)
  The six techniques, defensive rules and structured output schemas. Use for: prompt-technique and role questions.
- [Prompt evaluation](../docs/reference/EVALUATION.md)
  Offline and dated live rankings with explicit limits. Use for: "which prompt works best" with the sample-size caveat.
- [Security notes](../docs/reference/SECURITY.md) and [demo script](../docs/user/DEMO.md)
  Guardrail pipeline, canary, strict mode and off-topic/injection walkthrough. Use for: the security demo.
- [Session state](../src/interview_practice/session.py)
  Shows that each session gets a fresh random canary. Use for: interpreting `prompt_hash` in the comparison script.

The canonical LMS URL is recorded in `../docs/reports/COURSE_COMPLIANCE.md`. An
unauthenticated fetch returned HTTP 404 on 2026-11-16, and further link
collection is suspended by owner decision; do not guess replacement URLs.

## Wisdom (Communities)

- Project review with the learner's STL — the real feedback loop for this mission. Use for: testing whether explanations survive a live reviewer.
- No online community has been selected. Do not keep proposing one unless the learner asks.

## Gaps

- No high-trust external OpenRouter documentation is captured for temperature, top-p and reasoning effort. Until one is captured with approval, attribute model-parameter claims to the local developer settings reference and the app code, and label them as app-level guidance rather than vendor doctrine.
- No live settings comparison is recorded: `compare_settings.py --live` needs an OpenRouter key. Treat the five offline rows as a harness demonstration, not a model-quality result.
- The captured LMS text and `../docs/reports/COURSE_COMPLIANCE.md` give different review dates; confirm the actual slot with the learner before relying on it, and leave the stale doc unchanged.
