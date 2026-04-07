#!/usr/bin/env python3
"""Scan for hardcoded absolute filesystem paths in repository code/docs."""

from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
TARGET_DIRS = [ROOT / "scripts", ROOT / "src", ROOT / "backend", ROOT / "docs"]
EXTS = {".py", ".sh", ".md", ".yaml", ".yml", ".json"}

# Machine-specific absolute paths (Unix + Windows drive)
PATTERNS = [
    re.compile(r"/Users/[A-Za-z0-9_.-]+/"),
    re.compile(r"[A-Za-z]:\\\\"),
]

IGNORE_PARTS = {
    "/docs/historical/",
    "/sales/node_modules/",
    "/frontend/node_modules/",
    "/.venv/",
    "/venv/",
    "/.venv_test_iso/",
}


def _skip(path: Path) -> bool:
    s = str(path)
    return any(part in s for part in IGNORE_PARTS)


def main() -> int:
    findings: list[tuple[Path, int, str]] = []
    for base in TARGET_DIRS:
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in EXTS or _skip(p):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for i, line in enumerate(text.splitlines(), start=1):
                if any(rx.search(line) for rx in PATTERNS):
                    findings.append((p.relative_to(ROOT), i, line.strip()))

    if not findings:
        print("[check_hardcoded_paths] OK: no hardcoded absolute paths found")
        return 0

    print(f"[check_hardcoded_paths] Found {len(findings)} potential hardcoded absolute paths")
    for p, ln, line in findings[:200]:
        print(f"  - {p}:{ln}: {line}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
