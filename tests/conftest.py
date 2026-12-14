import os

import pytest

from backend.config import Settings

# The backend reads .env from the working directory, and docker compose wants
# one in the repository root. Keep a developer's .env out of the test run, so
# settings come only from the environment and the defaults, as in CI.
Settings.model_config["env_file"] = None

_BASE_ENV = os.environ.copy()
_RUNTIME_ENV_PREFIXES = ("PYTEST_",)


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "integration: tests exercising broader multi-component flows",
    )


def _should_preserve_runtime_env(key: str) -> bool:
    return any(key.startswith(prefix) for prefix in _RUNTIME_ENV_PREFIXES)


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
    """Reset the cached backend settings before and after each test."""
    from backend.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
