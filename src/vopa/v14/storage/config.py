"""VOPA home directory management."""

from pathlib import Path


def get_vopa_home() -> Path:
    """Get VOPA home directory (~/.vopa/), creating if needed."""
    home = Path.home() / ".vopa"
    home.mkdir(parents=True, exist_ok=True)
    return home


def get_default_db_path() -> Path:
    """Get default SQLite database path (~/.vopa/vopa.db)."""
    return get_vopa_home() / "vopa.db"
