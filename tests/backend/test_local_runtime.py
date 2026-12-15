"""The local runtime launcher (vopa-local): configuration it derives, without starting services."""

import json
import os
import stat
import time

import pytest
from miniopy_async import Minio

from backend.config import Settings
from backend.local import runtime
from backend.local.services import EmbeddedPostgres
from backend.services.local_object_store import LocalObjectStore
from backend.services.storage import create_object_store


def test_data_dir_can_be_overridden(monkeypatch, tmp_path):
    monkeypatch.setenv("VOPA_LOCAL_DATA_DIR", str(tmp_path / "vopa"))

    assert runtime.default_data_dir() == tmp_path / "vopa"


def test_data_dir_on_macos(monkeypatch, tmp_path):
    monkeypatch.delenv("VOPA_LOCAL_DATA_DIR", raising=False)
    monkeypatch.setattr(runtime.sys, "platform", "darwin")
    monkeypatch.setattr(runtime.Path, "home", lambda: tmp_path)

    assert runtime.default_data_dir() == tmp_path / "Library" / "Application Support" / "VOPA"


def test_data_dir_on_linux_follows_xdg(monkeypatch, tmp_path):
    monkeypatch.delenv("VOPA_LOCAL_DATA_DIR", raising=False)
    monkeypatch.setattr(runtime.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))

    assert runtime.default_data_dir() == tmp_path / "share" / "vopa"


def test_postgres_socket_falls_back_to_a_short_path():
    short = runtime.Path("/data/vopa")
    long = runtime.Path("/data") / ("x" * 120)

    assert runtime.postgres_socket_dir(short) == short / "run"
    fallback = runtime.postgres_socket_dir(long)
    assert len(str(fallback / ".s.PGSQL.5432")) <= 104
    assert fallback == runtime.postgres_socket_dir(long)  # stable for the same folder


def test_database_url_quotes_a_socket_path_with_spaces(tmp_path):
    socket_dir = tmp_path / "Application Support" / "VOPA" / "run"
    postgres = EmbeddedPostgres(tmp_path / "pg", socket_dir, tmp_path / "pg.log")

    url = postgres.database_url("vopa")

    assert url.startswith("postgresql+asyncpg://postgres@/vopa?host=")
    assert "Application%20Support" in url
    from sqlalchemy.engine import make_url

    assert make_url(url).query["host"] == str(socket_dir)


def _env(**overrides):
    values = dict(
        dotenv={"OPENROUTER_API_KEY": "from-dotenv", "GENERATION_MODEL": "m-dotenv"},
        base={"GENERATION_MODEL": "m-shell", "DATABASE_URL": "postgresql://elsewhere"},
        data_dir=runtime.Path("/data"),
        api_port=8765,
        falkordb_port=60001,
        database_url="postgresql+asyncpg://postgres@/vopa?host=/data/run",
        signing_key="key",
        frontend_dist=runtime.Path("/repo/frontend/dist-local"),
    )
    values.update(overrides)
    return runtime.service_env(**values)


def test_service_env_points_every_service_at_the_local_ones():
    env = _env()

    assert env["LOCAL_PUBLIC_RUNTIME"] == "true"
    assert env["DATABASE_URL"] == "postgresql+asyncpg://postgres@/vopa?host=/data/run"
    assert env["FALKORDB_HOST"] == "127.0.0.1" and env["FALKORDB_PORT"] == "60001"
    assert env["ARQ_REDIS_URL"] == "redis://127.0.0.1:60001/1"
    assert env["REDIS_URL"] == "redis://127.0.0.1:60001/2"
    assert env["STORAGE_BACKEND"] == "local"
    assert env["LOCAL_STORAGE_DIR"] == "/data/storage"
    assert env["LOCAL_STORAGE_PUBLIC_URL"] == "http://127.0.0.1:8765"
    assert json.loads(env["CORS_ORIGINS"]) == ["http://127.0.0.1:8765"]
    assert env["FRONTEND_DIST_DIR"] == "/repo/frontend/dist-local"


def test_service_env_keeps_the_key_and_lets_the_shell_win_over_dotenv():
    env = _env()

    assert env["OPENROUTER_API_KEY"] == "from-dotenv"
    assert env["GENERATION_MODEL"] == "m-shell"


def test_service_env_without_frontend():
    assert _env(frontend_dist=None)["FRONTEND_DIST_DIR"] == ""


def test_service_env_is_valid_backend_settings(monkeypatch):
    for key, value in _env().items():
        if key.isupper():
            monkeypatch.setenv(key, value)

    settings = Settings()

    assert settings.storage_backend == "local"
    assert settings.cors_origins == ["http://127.0.0.1:8765"]
    assert settings.local_public_runtime is True
    assert settings.falkordb_port == 60001


def test_signing_key_is_created_once_and_private(tmp_path):
    path = tmp_path / "storage-signing-key"

    first = runtime.load_signing_key(path)
    second = runtime.load_signing_key(path)

    assert first == second and len(first) >= 32
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_frontend_needs_build(tmp_path):
    frontend = tmp_path / "frontend"
    (frontend / "src").mkdir(parents=True)
    source = frontend / "src" / "main.tsx"
    source.write_text("x")
    dist = frontend / "dist-local"

    assert runtime.frontend_needs_build(frontend, dist)  # never built

    dist.mkdir()
    (dist / "index.html").write_text("<html>")
    past = time.time() - 60
    os.utime(source, (past, past))
    assert not runtime.frontend_needs_build(frontend, dist)

    os.utime(source, None)
    assert runtime.frontend_needs_build(frontend, dist)


def test_only_one_launcher_per_data_folder(tmp_path):
    lock = tmp_path / "run" / "vopa-local.lock"

    with runtime.instance_lock(lock) as first:
        with runtime.instance_lock(lock) as second:
            assert first is True
            assert second is False
    with runtime.instance_lock(lock) as again:
        assert again is True


def test_next_start_stops_what_a_killed_launcher_left_running(tmp_path):
    pytest.importorskip("psutil")  # in the local extra
    import subprocess
    import sys

    sleeper = [sys.executable, "-c", "import time; time.sleep(60)"]
    api = subprocess.Popen([*sleeper, "backend.main:app"])
    other_program = subprocess.Popen(sleeper)
    state = tmp_path / "run" / "state.json"
    state.parent.mkdir()
    state.write_text(json.dumps({"pids": {"api": api.pid, "worker": other_program.pid}}))
    try:
        runtime.stop_leftover_processes(tmp_path)

        api.wait(timeout=10)
        # The worker's PID now belongs to another program, which is left alone.
        assert other_program.poll() is None
        assert not state.exists()
    finally:
        for process in (api, other_program):
            process.kill()
            process.wait()


def test_a_port_in_time_wait_counts_as_free():
    import socket

    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        client = socket.create_connection(("127.0.0.1", port))
        connection, _ = server.accept()
        connection.close()  # the server side closes first, so it holds TIME_WAIT
        client.close()

    runtime.ensure_port_free(port)


def test_port_in_use_is_reported(tmp_path):
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        with pytest.raises(runtime.LocalServiceError, match="--port"):
            runtime.ensure_port_free(sock.getsockname()[1])


def test_read_dotenv(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("OPENROUTER_API_KEY=\nCORS_ORIGINS='[\"http://a\"]'\n# comment\n")

    assert runtime.read_dotenv(env_file) == {
        "OPENROUTER_API_KEY": "",
        "CORS_ORIGINS": '["http://a"]',
    }
    assert runtime.read_dotenv(tmp_path / "missing") == {}


def test_object_store_follows_the_storage_setting(tmp_path):
    local = create_object_store(
        Settings(
            _env_file=None,
            storage_backend="local",
            local_storage_dir=str(tmp_path),
            local_storage_signing_key="key",
        )
    )
    minio = create_object_store(Settings(_env_file=None))

    assert isinstance(local, LocalObjectStore)
    assert isinstance(minio, Minio)
    with pytest.raises(ValueError, match="LOCAL_STORAGE_DIR"):
        create_object_store(Settings(_env_file=None, storage_backend="local"))


def test_check_mode_is_parsed():
    args = runtime.parse_args(["--check", "--port", "9000", "--no-browser"])

    assert args.check and args.no_browser and args.port == 9000
