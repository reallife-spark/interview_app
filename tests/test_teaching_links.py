"""The teaching pack's links resolve and its check script catches broken ones."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts" / "check_teaching_links.py"
LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
HTML_LINK = re.compile(r'(?:href|src)="([^"]+)"')


def _broken_links(teaching: Path) -> list[str]:
    broken: list[str] = []
    for page in sorted(teaching.rglob("*.md")):
        for target in LINK.findall(page.read_text(encoding="utf-8")):
            if re.match(r"^(https?:|mailto:|#)", target):
                continue
            path = (page.parent / target.split("#", 1)[0]).resolve()
            if not path.exists():
                broken.append(f"{page.relative_to(teaching)}: {target}")
    return broken


def test_every_teaching_markdown_link_resolves() -> None:
    assert _broken_links(ROOT / "teaching") == []


def test_every_teaching_html_link_resolves() -> None:
    teaching = ROOT / "teaching"
    broken: list[str] = []
    for page in sorted(teaching.rglob("*.html")):
        for target in HTML_LINK.findall(page.read_text(encoding="utf-8")):
            if re.match(r"^(https?:|mailto:|#)", target):
                continue
            resolved = (page.parent / target.split("#", 1)[0]).resolve()
            if not resolved.exists():
                broken.append(f"{page.relative_to(teaching)}: {target}")
    assert broken == []


def test_checker_rejects_a_broken_link(tmp_path: Path) -> None:
    teaching = tmp_path / "teaching"
    teaching.mkdir()
    (teaching / "PAGE.md").write_text("[missing](missing.md)\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(CHECKER), str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "PAGE.md: missing.md" in result.stdout


def test_checker_rejects_a_broken_html_link(tmp_path: Path) -> None:
    lessons = tmp_path / "teaching" / "lessons"
    lessons.mkdir(parents=True)
    (lessons / "PAGE.html").write_text(
        '<a href="missing.html">x</a>\n', encoding="utf-8"
    )

    result = subprocess.run(
        [sys.executable, str(CHECKER), str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "lessons/PAGE.html: missing.html" in result.stdout


def test_checker_accepts_the_repository_tree() -> None:
    result = subprocess.run(
        [sys.executable, str(CHECKER)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
