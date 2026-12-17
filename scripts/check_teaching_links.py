"""Fail when a relative link in the teaching pack does not resolve."""

from __future__ import annotations

import re
import sys
from pathlib import Path

LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
HTML_LINK = re.compile(r'(?:href|src)="([^"]+)"')
EXTERNAL = re.compile(r"^(https?:|mailto:|#)")


def broken_links(teaching: Path) -> list[str]:
    """Return unresolvable Markdown and HTML links as ``page: target``."""
    broken: list[str] = []
    pages = (
        page
        for page in teaching.rglob("*")
        if page.is_file() and page.suffix in {".md", ".html"}
    )
    for page in sorted(pages):
        pattern = LINK if page.suffix == ".md" else HTML_LINK
        for target in pattern.findall(page.read_text(encoding="utf-8")):
            if EXTERNAL.match(target):
                continue
            resolved = (page.parent / target.split("#", 1)[0]).resolve()
            if not resolved.exists():
                broken.append(f"{page.relative_to(teaching)}: {target}")
    return broken


def main() -> int:
    if len(sys.argv) > 1:
        root = Path(sys.argv[1]).resolve()
    else:
        root = Path(__file__).resolve().parents[1]
    broken = broken_links(root / "teaching")
    for item in broken:
        print(f"BROKEN {item}")
    if broken:
        print(f"{len(broken)} broken teaching link(s)")
        return 1
    print("teaching links: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
