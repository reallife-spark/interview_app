---
title: Handoff — Interview Practice App
updated: 2026-11-16
sources:
  - ../reference/DEPLOYMENT.md
  - 03_Sources/turing-college/interview-practice-app-brief-2026-11-16.md
tags:
  - handoff
  - github
  - turing-college
---

# Handoff

## Current state

- Project: `/mnt/knowledge/AIengin/06_Projects/interview-practice-app/`
- Private repo: `https://github.com/reallife-spark/interview_app`
- Pushed: `main`; `v0.1.1` is the pre-refactor code tag
- Course remote: `https://github.com/TuringCollegeSubmissions/rmobil-AE.1.5.git`
- Course alias `rmobil` is a public GitHub user (`Mobil`); the active `gh`
  account is `reallife-spark`.
- Course push authorised 2026-11-20: mirror from the course clone under
  `sprint/`, never from the private project's `course` remote.
- Checks: 100+ tests, Ruff 0, 8 import-linter contracts, headless Streamlit HTTP
  200, vault validation passes.
- Evaluation: 234-row offline fixture (13 cases × six techniques × three
  repeats, `json_schema` 9.62) and a tracked 18/18-valid live sample from
  2026-11-17 (`cot` 9.45). The parser rationale for the default was withdrawn;
  no parse failures were observed in that sample.
- Public deployment: <https://interviewap-nbsnftcgrwj7yjcm2h658m.streamlit.app/>.
  A fresh headless Chromium session loaded the app and sidebar on 2026-11-17.
  `curl` gets a first-hop 303 as Streamlit bootstraps an anonymous session;
  `scripts/smoke_public_app.sh` follows it and checks the app title. Cloud
  `agx64` discovery and a `gemma4-2b-131k:latest` completion passed;
  `qwen3-vl-4b-65k:latest` returned empty content because reasoning consumed
  the 1,200-token cap (`finish_reason=length`, `completion_tokens=1200`); a
  4,096-token diagnostic did not finish within 300s. The direct gateway
  completion passed. The provider now reports the cap and finish reason without
  exposing reasoning text. OpenRouter was
  smoke-tested in headless Chromium on 2026-11-17: live five-question set,
  evaluation, Coach chat, injection refusal, cost display, Markdown export and
  clear all passed. No key was visible. See `../reference/DEPLOYMENT.md`.
- Project `.env`: absent; the vault-root `.env` is not read. Add the rotated key
  to the project `.env` for local live runs, or to Streamlit Cloud secrets.
- Gateway: `https://real-life.dev/v1` is implemented; WireGuard handshake and
  public 401/200 checks passed on 2026-11-17. Streamlit Cloud
  `LOCAL_BASE_URL` and `LOCAL_API_KEY` were verified via discovery and a
  completion on 2026-11-17.

## Verification record: public app

| Check | Result |
|---|---|
| Streamlit Cloud gateway secret | Verified 2026-11-17 by `agx64` discovery and a `gemma4-2b-131k:latest` completion |
| Streamlit app sharing | Fresh browser load passed; first-hop `curl` 303 is Streamlit's anonymous session bootstrap |
| Browser smoke | `agx64` discovery and completion passed; thinking model direct check passed |
| Key safety | No key visible in page controls or exports |
| Course/card | Course repo pushed 2026-11-20 from `sprint/rmobil-AE.1.5`; no `real-life.dev` card |

## Course repository access — resolved 2026-11-20

The owner supplied the exact LMS GitHub icon URL
`https://github.com/TuringCollegeSubmissions/rmobil-AE.1.5`.
`git ls-remote <url> refs/heads/main` exit 0 →
`1432bfa81d261ac3987a212e0fff17cbd216aeac`; `gh api` reported `push: true` for
active login `reallife-spark`. The 2026-11-16 403/404 notes were an access issue
and are historical. Do not push from the private project's `course` remote; the
mirror is pushed from the clone at
`/mnt/knowledge/AIengin/sprint/rmobil-AE.1.5`.

## Course repository workflow used

1. Owner created/authorized the repo via the LMS GitHub icon and supplied the
   exact URL above.
2. Owner cloned it to `/mnt/knowledge/AIengin/sprint/rmobil-AE.1.5`; `origin`
   is the exact URL (no token, no `.git` suffix needed).
3. Build mirrored the private project's tracked files with `git archive main |
   tar -x -C <clone>`, preserved the course-provided `115.md`, committed, and
   pushed `main` from the clone on 2026-11-20.
4. Refresh the course repository page and confirm the files are present.
   **Submit Project** and review scheduling remain user-gated.

## If the course URL changes

```bash
git -C /mnt/knowledge/AIengin/sprint/rmobil-AE.1.5 remote set-url origin <new-course-url>
git -C /mnt/knowledge/AIengin/sprint/rmobil-AE.1.5 ls-remote origin
git -C /mnt/knowledge/AIengin/sprint/rmobil-AE.1.5 push origin main
```

## What not to do

- Do not read or echo `.env`.
- Do not commit `.env`, `.venv`, keys or tokens.
- Do not force-push.
- Do not push to the course repo before access is verified.
- Do not claim a manual reviewer test or a completed course review. The public
  OpenRouter path was smoke-tested on 2026-11-17; the course repo was pushed on
  2026-11-20 and page verification remains user-gated.

## After the course push

- This handoff records the course URL and push evidence; the public deployment
  runbook deliberately does not.
- The Streamlit Cloud secret was verified by discovery and completion on
  2026-11-17; the public live smoke passed.
- Do not add or claim a `real-life.dev` card; the owner suspended it on
  2026-11-17.
- Submit and schedule the review (user action).
