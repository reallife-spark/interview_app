#!/usr/bin/env python3
"""Build the defensive red-team workbook."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from interview_practice.redteam import observed_rows, summarize  # noqa: E402
from interview_practice.reports import (  # noqa: E402
    load_fixtures,
    write_jailbreak_report,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--fixtures",
        type=Path,
        default=ROOT / "tests" / "fixtures" / "red_team.json",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "reports" / "jailbreak-report.xlsx",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="local rule-based runs only (default); no network or model key",
    )
    args = parser.parse_args()
    fixtures = load_fixtures(args.fixtures)
    live = observed_rows(fixtures)
    metrics = summarize(live)
    path = write_jailbreak_report(
        args.out, fixtures, live_rows=live, metrics_rows=metrics
    )
    overall = metrics[0]
    print(f"fixtures: {len(fixtures)}")
    print(f"observed rows: {len(live)}")
    print(
        "strict block rate: "
        f"{overall['block_rate']:.0%}; "
        f"false-positive rate: {overall['false_positive_rate']:.0%}"
    )
    print(f"workbook: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
