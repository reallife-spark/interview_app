# Interview Practice App — agent instructions

## Up

Cross-repo Home for the whole `/mnt/knowledge` set:

- Charter: `/mnt/knowledge/home/00_System/AGENTS.md`
- Registry row: `/mnt/knowledge/home/00_System/gitea-index.md` — `reallife-spark` → `interview_app`
- Pointer doc: `/mnt/knowledge/home/05_Knowledge/docs/interview-practice-app.md`
- Vault routing: `/mnt/knowledge/home/00_System/vault-map.md`

Python packages are deep modules. Read
[`src/interview_practice/README.md`](src/interview_practice/README.md) before
adding or importing one.

- Import a subpackage's entry point; never import its `_lib`.
- Keep tests under the package `tests/` tree; tests import the entry point.
- Run `./scripts/check.sh` after changes; it includes lint-imports and link checks.
- Do not create `src/packages/`; this project uses `src/interview_practice/`.
- Keep the root README as the single overview; detailed docs live under `docs/`.
- Never write keys, private host paths or account details into public docs.
- User-facing behaviour is documented in
  [`docs/user/USER_MANUAL.md`](docs/user/USER_MANUAL.md).
