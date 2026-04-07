import ast
import os
from functools import lru_cache
from pathlib import Path

import pytest

# Disable rate limiting for all tests
os.environ["PCVM_RATE_LIMIT_ENABLED"] = "false"
_BASE_ENV = os.environ.copy()

_LEGACY_MARKER = "legacy"
_LEGACY_ENV = "VOPA_INCLUDE_LEGACY_TESTS"
_RUNTIME_ENV_PREFIXES = ("PYTEST_",)


def pytest_addoption(parser):
    parser.addoption(
        "--include-legacy",
        action="store_true",
        default=False,
        help="Include legacy/non-canonical test suites in collection.",
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "legacy: tests targeting legacy or non-canonical surfaces excluded from the main repo-wide runner",
    )
    config.addinivalue_line(
        "markers",
        "integration: tests exercising broader multi-component flows",
    )


def _include_legacy(config) -> bool:
    return config.getoption("--include-legacy") or os.environ.get(_LEGACY_ENV) == "1"


def _is_legacy_import(module_name: str) -> bool:
    if module_name == "backend.deps" or module_name.startswith("backend.deps."):
        return True
    if module_name == "pcvm" or module_name.startswith("pcvm."):
        return True
    if module_name == "vopa" or module_name.startswith("vopa."):
        return not module_name.startswith("vopa.v14.")
    return False


def _should_preserve_runtime_env(key: str) -> bool:
    return any(key.startswith(prefix) for prefix in _RUNTIME_ENV_PREFIXES)


@lru_cache(maxsize=None)
def _file_uses_legacy_surface(path_str: str) -> bool:
    path = Path(path_str)
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(_is_legacy_import(alias.name) for alias in node.names):
                return True
        elif isinstance(node, ast.ImportFrom) and node.module:
            if _is_legacy_import(node.module):
                return True
    return False


def _is_legacy_test_path(path: Path) -> bool:
    return path.suffix == ".py" and path.name.startswith("test_") and _file_uses_legacy_surface(str(path))


def pytest_ignore_collect(collection_path, config):
    path = Path(str(collection_path))
    if _include_legacy(config):
        return None
    if _is_legacy_test_path(path):
        return True
    return None


def pytest_collection_modifyitems(config, items):
    for item in items:
        path = Path(str(item.fspath))
        if _is_legacy_test_path(path):
            item.add_marker(_LEGACY_MARKER)

@pytest.fixture(autouse=True)
def _restore_environment():
    """Keep collection-time and test-time env mutations from leaking across the suite."""
    yield
    current_keys = set(os.environ)
    original_keys = set(_BASE_ENV)
    for key in current_keys - original_keys:
        if _should_preserve_runtime_env(key):
            continue
        os.environ.pop(key, None)
    for key in original_keys:
        if _should_preserve_runtime_env(key):
            continue
        if os.environ.get(key) != _BASE_ENV[key]:
            os.environ[key] = _BASE_ENV[key]


@pytest.fixture(autouse=True)
def reset_settings():
    """Reset settings caches before each test."""
    from backend.config import get_settings as get_backend_settings
    from pcvm.config import get_settings as get_pcvm_settings

    get_backend_settings.cache_clear()
    get_pcvm_settings.cache_clear()
    yield
    get_backend_settings.cache_clear()
    get_pcvm_settings.cache_clear()
