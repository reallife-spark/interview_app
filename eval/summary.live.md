# Prompt evaluation

- Mode: **live**
- Date: **2026-11-17**
- Model: **openai/gpt-6-luna**
- Cost: **$0.005815**
- Cases: **3** per technique
- Repeats per case: **1 repeat**
- Techniques: **6**
- Prompt version: **2026-11-16**
- Judge: **not used** (deterministic rubric only)

> Historical sample: 3 cases, one run each, capability-free catalog. Regenerate with python scripts/evaluate_prompts.py --live for the 13-case, 3-repeat harness.

## Ranking

| Rank | Technique | Avg / 10 | Range (min–max) | Repeat spread | Failures | Valid |
|---:|---|---:|---:|---:|---:|---:|
| 1 | cot | 9.45 | 9.12–9.62 | 0.00 | 0/3 | 3/3 |
| 2 | few_shot | 9.21 | 8.38–9.62 | 0.00 | 0/3 | 3/3 |
| 3 | chained | 8.87 | 7.88–9.62 | 0.00 | 0/3 | 3/3 |
| 4 | zero_shot | 8.71 | 7.88–9.62 | 0.00 | 0/3 | 3/3 |
| 5 | role_persona | 8.45 | 6.62–9.62 | 0.00 | 0/3 | 3/3 |
| 6 | json_schema | 7.71 | 5.38–9.12 | 0.00 | 0/3 | 3/3 |

**Best in this run:** `cot`

## Method

Each technique generated question sets for 3 hand-labelled
cases, repeated 1 time(s). The rank shows the mean
score with the observed min–max range and within-case repeat spread,
so variance across repeats is visible. The
score is 50% shape and 50% expected-concept coverage. Shape weights
category coverage (30%), answer-point specificity (30%), difficulty
match (15%), question length (15%) and requested count (10%). Live runs
use the app's temperature, response-format capability and reasoning
setting, not a capability-free harness engine.

## Limitation

This is a **small live sample**. It records the model, date, cost and
observed rows, but it does not establish general model quality. All
techniques request a strict schema where the catalog reports the
capability, so parse-failure counts are the evidence for or against a
parser-based reason to keep any default.
