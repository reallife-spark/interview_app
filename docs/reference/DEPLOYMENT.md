---
title: Deployment and submission — Interview Practice App
updated: 2026-11-19
sources:
  - ../reports/VERIFICATION.md
  - ../../README.md
tags:
  - deployment
  - github
  - streamlit
  - turing-college
---

# Deployment and submission

## Repositories

The public runbook uses repository and account placeholders. The owner keeps the
actual remote names, login and course-push record in the internal
[handoff](../internal/HANDOFF.md); they are not part of the public docs.

Verify `gh auth status` shows the intended account before creating or pushing a
private backup. The course submission is a separate clone, not a remote of this
project. Do not claim submission or review completion.

## Local setup

```bash
cd /path/to/interview-practice-app
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

Add the key to `.env` locally:

```text
OPENROUTER_API_KEY=your-key-here
OPENROUTER_MODEL=openai/gpt-6-luna
```

Never commit `.env`. The `.gitignore` already excludes it.

## Run locally

```bash
streamlit run app.py
```

Open `http://localhost:8501`. OpenRouter mode is the normal path and requires
the key and a course-allowed model. For the offline developer demo, run
`PROVIDER=demo streamlit run app.py`; without a key or that flag the app reports
the missing key.

## Pre-deployment checks

```bash
pytest -q
ruff check .
python scripts/evaluate_prompts.py --demo
python scripts/red_team_prompts.py --demo
```

Expected on this host (2026-11-26): 220 tests, Ruff 0, 234 evaluation rows
(13 cases × six techniques × three repeats), red-team fixtures pass.

## Safety findings and decisions

The downloadable jailbreak workbook records observed guardrail runs in its
**Live** sheet, block and false-positive rates in **Metrics**, and the decisions
below in **Decisions**. Regenerate with
`python scripts/jailbreak_report.py --demo`; the same live rows are built when
**Build jailbreak report** is pressed in Developer settings.

| Finding | Decision | Rationale and follow-up |
|---|---|---|
| Llama Prompt Guard 2 classifier | Deferred | The defensive system prompt plus local rule rails cover the observed fixtures. A classifier adds latency and needs a labelled corpus first. Evaluate on `deepset/prompt-injections` plus realistic job descriptions, then revisit. |
| Presidio redaction before the model call | Deferred | The regex scanner already redacts common credential shapes before the request. Revisit if scanner false negatives appear in live traffic. |
| Providers that skip prompt storage | Owner action | OpenRouter can exclude providers that retain prompts; this is an account setting, not app code. Configure and verify in the OpenRouter dashboard. |
| Live model audit | Not run | CI has no model key, so the workbook reports observed rule-based runs only. Run with a key and record outcomes in the Live sheet. |

## Git remotes

Repository creation, the authorised account, the course URL and the dated push
evidence are internal handoff details in
[`docs/internal/HANDOFF.md`](../internal/HANDOFF.md). Mirror tracked files from a
dedicated course clone when the owner authorises a push; never push from this
project's `course` remote.

## Streamlit Community Cloud

### Exact deployment runbook

1. Sign in to <https://share.streamlit.io> with the authorised GitHub account.
2. Choose **Create app** → **Deploy a public app from GitHub**.
3. Repository: the project backup repository (see the internal handoff).
4. Branch: `main`.
5. Main file path: `app.py`.
6. Advanced settings → Python version: **3.12**. The repository also carries
   `runtime.txt` with `python-3.12`.
7. Add these secrets in the Streamlit app settings. Use placeholders locally;
   never commit real values:

   ```toml
   OPENROUTER_API_KEY = "your-key-here"
   OPENROUTER_MODEL = "openai/gpt-6-luna"
   OPENROUTER_TIMEOUT_SECONDS = 60
   MAX_OUTPUT_TOKENS = 1200
   MAX_CALLS = 20
   SESSION_COST_CAP_USD = 0.50
   ```

   The committed template is `.streamlit/secrets.toml.example`.
8. Deploy. Public URL (recorded 2026-11-17):
   <https://interviewap-nbsnftcgrwj7yjcm2h658m.streamlit.app/>.
9. Open the public URL and verify:
   - the page loads without a server error;
   - for a local developer run, **Demo** works with no network when
     `PROVIDER=demo` is set; the public app does not show Demo;
   - **OpenRouter** provider works with the secret and can generate a question
     set;
   - one answer evaluation and one Coach message work;
   - off-topic refusal and soft/strict injection behaviour are visible;
   - the last-call cost/tokens/latency and session cap are visible;
   - Markdown/JSON export and Clear session work;
   - no key or job description appears in the page, export or error.

### Deployment preflight commands

```bash
test -f .env && stat -c '.env mode=%a' .env
git check-ignore .env
test -z "$(git ls-files .env)"
PYTHONPATH=src python -c "from interview_practice.config import Settings; s=Settings.from_env(); print(s.provider, s.model, bool(s.openrouter_api_key))"
./scripts/check.sh
```

For the public app, `.env` is not present. Streamlit Cloud reads secrets through
`st.secrets`; the app merges them in `_runtime_settings()`.

### Public smoke status

Observed checks from 2026-11-17 are in
[`docs/reports/VERIFICATION.md`](../reports/VERIFICATION.md). Re-run
`./scripts/smoke_public_app.sh` for the current state; a first-hop 303 is
Streamlit's anonymous session bootstrap, not a failure.

## agx64 public gateway (2026-11-17)

The public OpenAI-compatible gateway is configured by the deployment owner.
It exposes only `/healthz`, `/v1/models`, `/v1/chat/completions` and
`/v1/embeddings`. `/v1/*` returns 401 without the server-side bearer token and
200 with it. No direct Ollama port or `/api/*` route is exposed.

Set these in Streamlit Cloud secrets to enable the `agx64` option:

```toml
LOCAL_BASE_URL = "https://<gateway-host>/v1"
LOCAL_API_KEY = "the server-side gateway token"
```

The Cloud secret was verified on 2026-11-17 by discovery and a completion from
the public app; no key appeared in the page controls. The gateway checks above
were also run from the build host. Repeatable checks are
`./scripts/smoke_public_app.sh` and
`LOCAL_API_KEY=... LOCAL_BASE_URL=... GATEWAY_HEALTH_URL=... ./scripts/smoke_gateway.sh`.

## Course submission

1. Confirm the course repo contains the project and history.
2. Click **Submit Project** in the LMS.
3. Schedule a project review. A review cannot be booked with less than 6 hours
   until the timeslot.
4. The reviewer is given access to the course repo. Double-check the correct
   repository before booking.
5. If a second review is needed, make improvements from the first review before
   booking it.

The learner starts with 6 correction points; scheduling costs one point and a
cancellation does not refund it. The LMS page is authoritative.

## Troubleshooting

| Symptom | Check |
|---|---|
| `OPENROUTER_API_KEY is required` | Add the key to `.env` or Streamlit secrets; set `PROVIDER=demo` only for offline developer use |
| `OpenRouter request failed (401)` | Key is invalid or lacks access |
| `OpenRouter request failed (429)` | Rate limit; wait or lower call frequency |
| Invalid JSON error | Switch to `JSON schema`; retry; do not trust malformed output |
| Local mode fails | Tunnel at `http://127.0.0.1:21464/v1` is down; no fallback |
| Streamlit Cloud cannot reach local mode | Expected; use OpenRouter, or `PROVIDER=demo` for offline developer use |
| `git push` rejected | Fetch/rebase; do not force-push without confirmation |
| Course repo has README | Merge or rebase; keep the course repo's history |

## What is not verified here

- The public Streamlit page was smoke-tested in **OpenRouter mode** in headless
  Chromium on 2026-11-17: five-question generation, evaluation, Coach chat,
  safety refusal, cost display, Markdown export and clear all passed.
- A dated OpenRouter evaluation sample was also run locally on 2026-11-17.
- No course submission or review was completed.
- The project `.env` is absent; the Cloud secret is configured and the public
  live path passed, but local live runs still need the project `.env`.
- These are user actions with their own credentials and confirmation gates.
