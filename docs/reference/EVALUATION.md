---
title: Prompt evaluation — Interview Practice App
updated: 2026-11-26
sources:
  - eval/results.csv
  - eval/summary.md
  - eval/results.live.csv
  - eval/summary.live.md
tags:
  - evaluation
  - prompt-engineering
  - interview-practice
---

# Prompt evaluation

## Question

Which of the six prompt techniques produces the most useful question set across
a labelled set of interview-preparation cases, and how stable is that ranking?

## Cases

The harness uses **13 hand-labelled cases**. Each case names the role, a
realistic job description, a difficulty, a requested question count and the
concepts a useful set should cover:

1. `rag_eval` — retrieval, grounding, latency, cost, regression.
2. `behavioural` — trade-offs, feedback, stakeholders, ambiguity.
3. `system_design` — versioning, safety, cost, rollback, evaluation.
4. `embeddings` — chunking, vector index, lexical and hybrid search.
5. `guardrails` — injection detection, secret redaction.
6. `budget` — call/spend caps, usage reporting.
7. `structured_output` — capability detection and schema validation.
8. `agent_tools` — typed tool arguments, retry, validation.
9. `cache` — prompt caching, batching, invalidation.
10. `monitoring` — traces, metrics, drift, alerts, runbook.
11. `privacy` — data minimisation, deletion, provider retention.
12. `team_collaboration` — feedback, trade-offs, stakeholder communication.
13. `incident` — detection, containment, recovery, post-mortem.

Every technique runs each case **three times**, so the ranking reports both the
mean and the observed min–max range and the average within-case repeat spread.

## Rubric

The score is a combination of two axes:

- **Shape (50%)** — category coverage (30%), answer-point specificity (30%),
  difficulty match (15%), question length (15%) and requested count (10%).
- **Concept coverage (50%)** — how many of the case's expected concepts appear
  in the questions, rationale or answer points.

The score is out of 10. It checks structure and expected-content coverage, not
whether a human interviewer would rate the question highly. A live run can be
inspected manually; an LLM judge is not used as ground truth.

## Harness configuration

The live harness builds its settings from the app's runtime values: temperature
`0.7`, the configured `top_p`, `max_tokens`/`max_output_tokens`, and the
configured reasoning effort. It fetches the OpenRouter catalog so capability
detection is real — a model that reports `structured_outputs` gets a strict
`json_schema` request, and one that only reports JSON mode gets `json_object`.
The old harness used a capability-free catalog and temperature `0.3`, so it did
not measure the requests the app actually sends.

The batch runner uses its own unthrottled `GlobalBudget`; the public app's
per-minute guard is not part of the measurement. Session call and cost caps
still apply.

The harness does **not** score with an LLM judge. The deterministic rubric above
is the only scorer. If judge scoring is enabled later, `judge_for()` selects
`anthropic/claude-sonnet-5.5` for an OpenAI-scored run (or an OpenAI model for an
Anthropic-scored run) and `validate_judge_model()` rejects a judge from the same
family as the model being scored. This configuration is covered by tests.

## Offline demo result

Prompt version: **2026-11-16**. Command:

```bash
python scripts/evaluate_prompts.py --demo
```

Outputs: `eval/results.csv`, `eval/summary.md`. Both are tracked in Git.

| Rank | Technique | Average / 10 | Range | Repeat spread |
|---:|---|---:|---:|---:|
| 1 | `json_schema` | 9.62 | 9.62–9.62 | 0.00 |
| 2 | `role_persona` | 8.50 | 8.12–9.12 | 0.00 |
| 3 | `few_shot` | 8.50 | 8.12–9.12 | 0.00 |
| 4 | `cot` | 8.50 | 8.12–9.12 | 0.00 |
| 5 | `chained` | 7.35 | 7.12–7.88 | 0.00 |
| 6 | `zero_shot` | 5.40 | 5.25–5.75 | 0.00 |

**Best in the offline fixture:** `json_schema`.

This is **not** a live model-quality result. The scripted provider is
deterministic, so the three repeats are identical and the repeat spread is zero
by construction. The fixture deliberately gives the schema variant more
expected concepts and answer points; it proves the harness and rubric run, not
that the live model behaves the same way.

## Live run

With an OpenRouter key available:

```bash
python scripts/evaluate_prompts.py --live --model openai/gpt-6-luna
```

Outputs are written to `eval/results.live.csv` and `eval/summary.live.md`. Both
are tracked in Git. The summary records the model, sample date, observed total
cost, case count, repeats, prompt version and limits. Run with `--use-judge` to
validate the cross-family judge configuration before any judge scoring is added.

## Live sample — 2026-11-17

A dated historical sample was run with `openai/gpt-6-luna`: 18 rows over three
cases, one run each, with the old capability-free harness. Total observed cost
was **$0.005815**. The tracked CSV is kept as a record of what that run
produced; it is not output from the current 13-case, three-repeat harness.

| Rank | Technique | Average / 10 | Range | Parse failures |
|---:|---|---:|---:|---:|
| 1 | `cot` | 9.45 | 9.12–9.62 | 0/3 |
| 2 | `few_shot` | 9.21 | 8.38–9.62 | 0/3 |
| 3 | `chained` | 8.87 | 7.88–9.62 | 0/3 |
| 4 | `zero_shot` | 8.71 | 7.88–9.62 | 0/3 |
| 5 | `role_persona` | 8.45 | 6.62–9.62 | 0/3 |
| 6 | `json_schema` | 7.71 | 5.38–9.12 | 0/3 |

All 18 rows parsed. There is no observed parse failure in that sample, so the
earlier argument for keeping `json_schema` as the default "because it gives the
parser a stable shape" is **withdrawn** — the data does not support it. The
current harness records parse failures per technique so a future live run can
test that claim instead of assuming it.

## Interpretation

- The default remains `json_schema` because it is deterministic in the offline
  fixture and request shape is stable there; this is a convenience choice, not
  a proven live-quality or parse-reliability advantage.
- The historical live sample favoured `cot` on three cases with one run each;
  that gap is within the observed range and is not a general quality claim.
- Keep the other techniques selectable for comparison and review demos.
- Use the tracked live CSV and its failure counts to revisit the default after a
  run with the current 13-case, three-repeat harness.
- Judge scoring is off. If it is added, the judge must come from a different
  model family, enforced by `validate_judge_model()`.

## Limits

- Thirteen cases with three repeats is a small, hand-labelled sample.
- Concept coverage is lexical, not semantic judgment.
- The rubric does not measure factual correctness or interview quality.
- The scripted demo cannot reveal model-specific behavior, and its zero repeat
  spread is an artefact of determinism.
- A live run may be limited by budget, model availability and latency.
- The historical live CSV predates the current harness configuration.
