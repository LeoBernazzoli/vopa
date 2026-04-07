#!/usr/bin/env python3
"""Remove local cache directories from repository workspace.

Safe defaults:
- removes __pycache__, .pytest_cache, .ruff_cache, .DS_Store
- skips virtual environments and dependency folders
"""

from __future__ import annotations

from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]
SKIP_PARTS = {
    "/.venv/",
    "/venv/",
    "/.venv_test_iso/",
    "/node_modules/",
    "/.next/",
    "/scorm_research/venv/",
    "/.git/",
}
CACHE_DIR_NAMES = {"__pycache__", ".pytest_cache", ".ruff_cache"}


def _skip(path: Path) -> bool:
    s = str(path)
    return any(part in s for part in SKIP_PARTS)


def main() -> None:
    removed_dirs: list[Path] = []
    removed_files: list[Path] = []

    for p in ROOT.rglob("*"):
        if _skip(p):
            continue
        if p.is_dir() and p.name in CACHE_DIR_NAMES:
            shutil.rmtree(p, ignore_errors=True)
            removed_dirs.append(p)
        elif p.is_file() and p.name == ".DS_Store":
            try:
                p.unlink()
                removed_files.append(p)
            except OSError:
                pass

    print(f"Removed cache dirs: {len(removed_dirs)}")
    print(f"Removed .DS_Store files: {len(removed_files)}")


if __name__ == "__main__":
    main()
