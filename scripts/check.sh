#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
export PYTHONPATH=src

if [[ -x .venv/bin/python ]]; then
  PYTHON=.venv/bin/python
else
  PYTHON=python3
fi

"$PYTHON" -m pytest -q
"$PYTHON" -m ruff check .
"$PYTHON" -m importlinter.cli lint-imports
"$PYTHON" scripts/check_teaching_links.py
"$PYTHON" scripts/check_doc_links.py
