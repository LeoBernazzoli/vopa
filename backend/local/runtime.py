"""Run VOPA on this computer without Docker: ``vopa-local``.

One command starts what the Docker stack runs in containers:

- PostgreSQL, embedded, with the same migrations as the Docker stack;
- redis-server with the FalkorDB module, for the knowledge graphs, the job
  queue and the progress channel;
- object storage, as folders on disk (STORAGE_BACKEND=local);
- the API, which also serves the built frontend, and the ARQ worker.

Sign-in is off: the API listens on 127.0.0.1 only and uses the local user
(LOCAL_PUBLIC_RUNTIME). LLM calls go to OpenRouter with the OPENROUTER_API_KEY
of the repository's .env file, as in the Docker stack.

Install the extra first (``uv sync --extra local``), then run ``uv run vopa-local``.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import webbrowser
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
from dotenv import dotenv_values

from backend.local.services import (
    EmbeddedFalkorDB,
    EmbeddedPostgres,
    LocalServiceError,
    find_free_port,
    terminate,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = REPO_ROOT / "frontend"
FRONTEND_DIST_DIR = FRONTEND_DIR / "dist-local"
DEFAULT_PORT = 8765
DATABASE_NAME = "vopa"
# The backend's own migration chain; see the comment on the migrate service in
# docker-compose.yml for why it is not "heads".
MIGRATION_TARGET = "v2@head"

# Inputs of the frontend build: a file newer than the build means a rebuild.
_FRONTEND_SOURCES = (
    "src",
    "public",
    "index.html",
    "package.json",
    "package-lock.json",
    "vite.config.ts",
    "tsconfig.json",
    "tsconfig.app.json",
)
# The key's value in .env.example, which means no key was set.
_PLACEHOLDER_KEY = "your_openrouter_api_key"
# Command-line markers of the processes this runtime starts, to recognise
# the ones a launcher that did not shut down left running.
_PROCESS_MARKERS = {"api": "backend.main:app", "worker": "backend.worker.WorkerSettings"}


def default_data_dir() -> Path:
    """Where the runtime keeps its databases and files."""
    override = os.environ.get("VOPA_LOCAL_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "VOPA"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "vopa"


def postgres_socket_dir(data_dir: Path) -> Path:
    """The run folder, or a short folder in the temp dir if that path is too long."""
    run_dir = data_dir / "run"
    if len(str(run_dir / ".s.PGSQL.5432")) <= 100:
        return run_dir
    digest = hashlib.sha256(str(data_dir).encode()).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"vopa-{digest}"


def read_dotenv(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    return {key: value for key, value in dotenv_values(path).items() if value is not None}


def load_signing_key(path: Path) -> str:
    """The key that signs local file URLs, created on first use."""
    if path.is_file():
        key = path.read_text().strip()
        if key:
            return key
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_urlsafe(32)
    path.write_text(key)
    path.chmod(0o600)
    return key


def service_env(
    *,
    dotenv: dict[str, str],
    base: dict[str, str],
    data_dir: Path,
    api_port: int,
    falkordb_port: int,
    database_url: str,
    signing_key: str,
    frontend_dist: Path | None,
) -> dict[str, str]:
    """Environment of the migrations, the API and the worker.

    Starts from the .env file and the current environment, which wins as it does
    for the backend's settings, then points every service setting at the local
    services. The values are exported, so libraries that read os.environ (LiteLLM,
    for graph queries) see OPENROUTER_API_KEY too.
    """
    env = dict(dotenv)
    env.update(base)
    api_url = f"http://127.0.0.1:{api_port}"
    env.update(
        {
            "LOCAL_PUBLIC_RUNTIME": "true",
            "DATABASE_URL": database_url,
            # Graphs live in database 0, the job queue in 1, the backend's keys in 2.
            "ARQ_REDIS_URL": f"redis://127.0.0.1:{falkordb_port}/1",
            "REDIS_URL": f"redis://127.0.0.1:{falkordb_port}/2",
            "FALKORDB_HOST": "127.0.0.1",
            "FALKORDB_PORT": str(falkordb_port),
            "STORAGE_BACKEND": "local",
            "LOCAL_STORAGE_DIR": str(data_dir / "storage"),
            "LOCAL_STORAGE_PUBLIC_URL": api_url,
            "LOCAL_STORAGE_SIGNING_KEY": signing_key,
            "CORS_ORIGINS": json.dumps([api_url]),
            "FRONTEND_DIST_DIR": str(frontend_dist) if frontend_dist else "",
        }
    )
    return env


def frontend_needs_build(frontend_dir: Path, dist_dir: Path) -> bool:
    index = dist_dir / "index.html"
    if not index.is_file():
        return True
    built_at = index.stat().st_mtime
    for name in _FRONTEND_SOURCES:
        source = frontend_dir / name
        paths = source.rglob("*") if source.is_dir() else [source]
        if any(path.is_file() and path.stat().st_mtime > built_at for path in paths):
            return True
    return False


def build_frontend(frontend_dir: Path, dist_dir: Path) -> None:
    """Build the frontend for the local runtime: same origin as the API, no sign-in."""
    npm = shutil.which("npm")
    if npm is None:
        raise LocalServiceError(
            "Building the frontend needs Node.js 22.12 or later (npm). "
            "Install it, or start with --no-frontend to run the API only."
        )
    env = {key: value for key, value in os.environ.items() if not key.startswith("VITE_")}
    env.update({"VITE_LOCAL_PUBLIC_RUNTIME": "true", "VITE_API_URL": "", "VITE_API_BASE_URL": ""})
    if not (frontend_dir / "node_modules").is_dir():
        subprocess.run([npm, "ci"], cwd=frontend_dir, env=env, check=True)
    subprocess.run(
        [npm, "run", "build", "--", "--outDir", str(dist_dir), "--emptyOutDir"],
        cwd=frontend_dir,
        env=env,
        check=True,
    )


def ensure_port_free(port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        # As uvicorn does, so connections of a server that just stopped, still
        # in TIME_WAIT, do not count as the port being in use.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as exc:
            raise LocalServiceError(
                f"Port {port} is already in use. Start with --port and another number."
            ) from exc


@contextmanager
def instance_lock(path: Path) -> Iterator[bool]:
    """Hold an exclusive lock on ``path``; yield False if another launcher holds it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


class LocalStack:
    """The services of one local runtime, started and stopped in order."""

    def __init__(
        self,
        data_dir: Path,
        api_port: int,
        *,
        frontend_dist: Path | None,
        base_env: dict[str, str],
        dotenv: dict[str, str],
    ) -> None:
        self.data_dir = data_dir
        self.api_port = api_port
        self.url = f"http://127.0.0.1:{api_port}"
        self.frontend_dist = frontend_dist
        self._base_env = base_env
        self._dotenv = dotenv
        self._state_file = data_dir / "run" / "state.json"
        logs = data_dir / "logs"
        self.postgres = EmbeddedPostgres(
            data_dir / "postgres", postgres_socket_dir(data_dir), logs / "postgres.log"
        )
        self.falkordb = EmbeddedFalkorDB(data_dir / "falkordb", logs / "falkordb.log", 0)
        self.api: subprocess.Popen | None = None
        self.worker: subprocess.Popen | None = None

    def start(self) -> None:
        print("Starting PostgreSQL...", flush=True)
        self.postgres.start()
        self.postgres.ensure_database(DATABASE_NAME)
        print("Starting FalkorDB...", flush=True)
        self.falkordb.port = find_free_port()
        self.falkordb.start()
        env = service_env(
            dotenv=self._dotenv,
            base=self._base_env,
            data_dir=self.data_dir,
            api_port=self.api_port,
            falkordb_port=self.falkordb.port,
            database_url=self.postgres.database_url(DATABASE_NAME),
            signing_key=load_signing_key(self.data_dir / "storage-signing-key"),
            frontend_dist=self.frontend_dist,
        )
        print("Applying database migrations...", flush=True)
        migration = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", MIGRATION_TARGET],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if migration.returncode != 0:
            raise LocalServiceError(f"Migrations failed:\n{migration.stderr[-3000:]}")
        print("Starting the API and the worker...", flush=True)
        self.api = self._spawn(
            [
                sys.executable,
                "-m",
                "uvicorn",
                _PROCESS_MARKERS["api"],
                "--host",
                "127.0.0.1",
                "--port",
                str(self.api_port),
            ],
            env,
        )
        self.worker = self._spawn([sys.executable, "-m", "arq", _PROCESS_MARKERS["worker"]], env)
        self._write_state()
        self._wait_for_api()

    def _spawn(self, command: list[str], env: dict[str, str]) -> subprocess.Popen:
        # A session of its own, so Ctrl+C reaches only the launcher, which then
        # stops everything in order.
        return subprocess.Popen(command, cwd=REPO_ROOT, env=env, start_new_session=True)

    def _wait_for_api(self, timeout: float = 120.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.api is not None and self.api.poll() is not None:
                raise LocalServiceError("The API stopped while starting; see its output above.")
            try:
                if httpx.get(f"{self.url}/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
        raise LocalServiceError(f"The API did not answer on {self.url} within {timeout:.0f}s.")

    def wait(self) -> str:
        """Block until the API or the worker exits; return which one."""
        while True:
            for name, process in (("API", self.api), ("worker", self.worker)):
                if process is None or process.poll() is not None:
                    return name
            time.sleep(1)

    def stop(self) -> None:
        terminate(self.worker)
        terminate(self.api)
        self.falkordb.stop()
        self.postgres.stop()
        self._state_file.unlink(missing_ok=True)

    def _write_state(self) -> None:
        state = {
            "url": self.url,
            "pids": {
                "api": self.api.pid if self.api else None,
                "worker": self.worker.pid if self.worker else None,
            },
        }
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        self._state_file.write_text(json.dumps(state))


def stop_leftover_processes(data_dir: Path) -> None:
    """Stop the API and worker of a launcher that was killed before it shut down.

    They run in sessions of their own, so they outlive it, and the API keeps the
    port. A process counts only if its command line is still the one this runtime
    started, so a reused process ID is left alone. PostgreSQL and FalkorDB are
    restarted by their own start().
    """
    state = read_state(data_dir)
    pids = state.get("pids") or {}
    if pids:
        import psutil

        for name, pid in pids.items():
            marker = _PROCESS_MARKERS.get(name)
            if not pid or not marker:
                continue
            try:
                process = psutil.Process(pid)
                if marker not in " ".join(process.cmdline()):
                    continue
                process.terminate()
                process.wait(timeout=20)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            except psutil.TimeoutExpired:
                process.kill()
    (data_dir / "run" / "state.json").unlink(missing_ok=True)


def read_state(data_dir: Path) -> dict:
    try:
        return json.loads((data_dir / "run" / "state.json").read_text())
    except (OSError, ValueError):
        return {}


def _require_local_extra() -> None:
    try:
        import pgembed  # noqa: F401
        import redislite  # noqa: F401
    except ImportError as exc:
        raise LocalServiceError(
            "The local runtime needs the 'local' extra: run `uv sync --extra local` "
            "(or start it with `uv run --extra local vopa-local`)."
        ) from exc


def _say(message: str, *, error: bool = False) -> None:
    """Print, unless the terminal is gone (its window was closed while stopping)."""
    try:
        print(message, file=sys.stderr if error else sys.stdout, flush=True)
    except OSError:
        pass


def _raise_stop(signum: int, _frame: object) -> None:
    # SIGTERM, or SIGHUP when the Terminal window closes: stop as for Ctrl+C.
    raise KeyboardInterrupt(signal.Signals(signum).name)


def _handle_stop_signals() -> None:
    signal.signal(signal.SIGTERM, _raise_stop)
    signal.signal(signal.SIGHUP, _raise_stop)


def _ignore_stop_signals() -> None:
    """While shutting down, finish the shutdown whatever arrives."""
    for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, signal.SIG_IGN)


def run(args: argparse.Namespace) -> int:
    data_dir = (args.data_dir or default_data_dir()).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    with instance_lock(data_dir / "run" / "vopa-local.lock") as acquired:
        if not acquired:
            url = read_state(data_dir).get("url")
            print(f"VOPA is already running at {url}." if url else "VOPA is already starting.")
            if url and not args.no_browser:
                webbrowser.open(url)
            return 0

        stack: LocalStack | None = None
        _handle_stop_signals()
        try:
            _require_local_extra()
            # Holding the lock, whatever the state file lists was left behind.
            stop_leftover_processes(data_dir)
            ensure_port_free(args.port)
            dotenv = read_dotenv(REPO_ROOT / ".env")
            key = os.environ.get("OPENROUTER_API_KEY") or dotenv.get("OPENROUTER_API_KEY")
            if key in (None, "", _PLACEHOLDER_KEY):
                print(
                    "Note: OPENROUTER_API_KEY is not set in .env. Documents upload, "
                    "but extraction stops at the first model call.",
                    flush=True,
                )
            frontend_dist = None
            if not args.no_frontend:
                if args.rebuild_frontend or frontend_needs_build(FRONTEND_DIR, FRONTEND_DIST_DIR):
                    print("Building the frontend...", flush=True)
                    build_frontend(FRONTEND_DIR, FRONTEND_DIST_DIR)
                frontend_dist = FRONTEND_DIST_DIR
            stack = LocalStack(
                data_dir,
                args.port,
                frontend_dist=frontend_dist,
                base_env=dict(os.environ),
                dotenv=dotenv,
            )
            stack.start()
            print(f"\nVOPA is running at {stack.url}", flush=True)
            print(f"Data folder: {data_dir}", flush=True)
            print("Press Ctrl+C to stop.\n", flush=True)
            if frontend_dist is not None and not args.no_browser:
                webbrowser.open(f"{stack.url}/")
            stopped = stack.wait()
            _say(f"The {stopped} stopped, so VOPA is shutting down.", error=True)
            return 1
        except KeyboardInterrupt:
            _say("\nStopping VOPA...")
            return 0
        except (LocalServiceError, subprocess.CalledProcessError) as exc:
            _say(f"Error: {exc}", error=True)
            return 1
        finally:
            _ignore_stop_signals()
            if stack is not None:
                stack.stop()


_CHECK_DOCUMENT = (
    b"# Local runtime check\n\nA short document that vopa-local --check uploads "
    b"to test storage, the job queue and the worker.\n"
)


def check_document_flow(url: str, timeout: float = 180.0) -> None:
    """Upload a document and follow it through storage, the queue and the worker.

    The check runs without an OpenRouter key, so the worker's extraction must
    stop at the first model call, which proves the job reached it.
    """
    with httpx.Client(base_url=url, timeout=30) as client:
        response = client.post(
            "/api/v1/documents", files={"file": ("check.md", _CHECK_DOCUMENT, "text/markdown")}
        )
        if response.status_code != 201:
            raise LocalServiceError(f"Upload answered {response.status_code}: {response.text}")
        document_id = response.json()["document_id"]

        download = client.get(f"/api/v1/documents/{document_id}/download").json()["url"]
        if client.get(download).content != _CHECK_DOCUMENT:
            raise LocalServiceError("The signed download URL did not return the uploaded file")

        deadline = time.monotonic() + timeout
        document: dict = {}
        while time.monotonic() < deadline:
            document = client.get(f"/api/v1/documents/{document_id}").json()
            if document.get("status") not in ("uploaded", "processing"):
                break
            time.sleep(1)
        error = document.get("error_message") or ""
        if document.get("status") != "error" or "OPENROUTER_API_KEY" not in error:
            raise LocalServiceError(
                f"Expected extraction to stop for the missing key, got {document.get('status')!r}: "
                f"{error[:300]}"
            )


def run_check(args: argparse.Namespace) -> int:
    """Start every service on a fresh data folder, run one document through, stop."""
    with tempfile.TemporaryDirectory(prefix="vopa-local-check-") as tmp:
        stack: LocalStack | None = None
        try:
            _require_local_extra()
            base_env = dict(os.environ)
            base_env["OPENROUTER_API_KEY"] = ""  # the check never calls a model
            stack = LocalStack(
                Path(tmp),
                find_free_port(),
                frontend_dist=None,
                base_env=base_env,
                dotenv={},
            )
            stack.start()
            print("Services are up; uploading a document...", flush=True)
            check_document_flow(stack.url)
            print("Local runtime check passed.", flush=True)
            return 0
        except (LocalServiceError, httpx.HTTPError, subprocess.CalledProcessError) as exc:
            print(f"Local runtime check failed: {exc}", file=sys.stderr)
            return 1
        finally:
            _ignore_stop_signals()
            if stack is not None:
                stack.stop()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="vopa-local", description="Run VOPA on this computer, without Docker."
    )
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT, help=f"port of the app (default {DEFAULT_PORT})"
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help=f"folder for databases and files (default {default_data_dir()})",
    )
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    parser.add_argument(
        "--no-frontend", action="store_true", help="run the API only, without the web app"
    )
    parser.add_argument(
        "--rebuild-frontend", action="store_true", help="build the web app even if it is current"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="start everything on a temporary folder, test one upload, and stop",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return run_check(args) if args.check else run(args)


if __name__ == "__main__":
    raise SystemExit(main())
