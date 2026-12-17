"""Test isolation for the process-wide public budget."""

from __future__ import annotations

import pytest

from interview_practice.session import process_budget


@pytest.fixture(autouse=True)
def reset_process_budget():
    budget = process_budget()
    budget.reset()
    yield
    budget.reset()
