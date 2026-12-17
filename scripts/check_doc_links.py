"""Fail when a relative Markdown link in the repository does not resolve.

External links and anchors are ignored. A link that escapes the repository is
reported as broken so vault-only paths cannot creep back into public docs.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
EXTERNAL = re.compile(r"^(?:https?:|mailto:|#)")


def broken_links(root: Path) -> list[str]:
    """Return unresolvable Markdown links as ``page: target``."""
    broken: list[str] = []
    for page in sorted(root.rglob("*.md")):
        if any(part in {".git", ".venv"} for part in page.parts):
            continue
        for target in LINK.findall(page.read_text(encoding="utf-8")):
            if EXTERNAL.match(target):
                continue
            relative = target.split("#", 1)[0]
            if not relative:
                continue
            resolved = (page.parent / relative).resolve()
            try:
                resolved.relative_to(root.resolve())
            except ValueError:
                broken.append(f"{page.relative_to(root)}: {target}")
                continue
            if not resolved.exists():
                broken.append(f"{page.relative_to(root)}: {target}")
    return broken


def main() -> int:
    root = (
        Path(sys.argv[1]).resolve()
        if len(sys.argv) > 1
        else Path(__file__).resolve().parents[1]
    )
    broken = broken_links(root)
    for item in broken:
        print(f"BROKEN {item}")
    if broken:
        print(f"{len(broken)} broken documentation link(s)")
        return 1
    print("documentation links: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
