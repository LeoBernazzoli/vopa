#!/usr/bin/env python3
"""Check local markdown links under docs/.

- validates only local file links
- ignores anchors, URLs, mailto, and regex-like pseudo links
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def _is_ignored_target(target: str) -> bool:
    t = target.strip()
    if not t:
        return True
    if t.startswith(("http://", "https://", "mailto:", "#")):
        return True
    if "://" in t:
        return True
    # Ignore markdown examples/pseudo-regex placeholders
    if any(ch in t for ch in {"[", "]", "{", "}", "\\", "|", "*", "+"}):
        return True
    return False


def main() -> int:
    missing: list[tuple[Path, str]] = []

    for md in DOCS.rglob("*.md"):
        text = md.read_text(encoding="utf-8", errors="ignore")
        for match in LINK_RE.finditer(text):
            target = match.group(1).strip()
            if _is_ignored_target(target):
                continue
            target = target.split("#", 1)[0].split("?", 1)[0].strip()
            if not target:
                continue
            resolved = (md.parent / target).resolve()
            if not resolved.exists():
                missing.append((md.relative_to(ROOT), target))

    if not missing:
        print("[check_docs_links] OK: no missing local links")
        return 0

    print(f"[check_docs_links] Missing local links: {len(missing)}")
    for md, target in missing:
        print(f"  - {md}: {target}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
