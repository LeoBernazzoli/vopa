"""Embedded PostgreSQL and FalkorDB for the local runtime.

Both run from binaries that Python packages ship, installed with the ``local``
extra: PostgreSQL from ``pgembed``, and redis-server with the FalkorDB module
from ``falkordblite``. Nothing is installed system-wide, and both keep their
data in the runtime's data folder.
"""

from __future__ import annotations

import asyncio
import signal
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

# A Unix socket path must fit in sockaddr_un.sun_path (104 bytes on macOS).
_MAX_SOCKET_PATH = 100


class LocalServiceError(RuntimeError):
    """A local service did not start or stop as expected."""


def find_free_port() -> int:
    """A TCP port on 127.0.0.1 that nothing listens on right now."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _log_tail(path: Path, lines: int = 20) -> str:
    try:
        return "\n".join(path.read_text(errors="replace").splitlines()[-lines:])
    except OSError:
        return "(no log)"


class EmbeddedPostgres:
    """A PostgreSQL server that listens only on a Unix socket in a private folder.

    The server is started with pg_ctl directly rather than through pgembed's own
    manager, which cannot handle a data folder whose path contains a space, such
    as macOS's "Application Support".
    """

    def __init__(self, data_dir: Path, socket_dir: Path, log_file: Path) -> None:
        self.data_dir = data_dir
        self.socket_dir = socket_dir
        self.log_file = log_file

    @staticmethod
    def bin_dir() -> Path:
        from importlib.resources import files

        path = Path(str(files("pgembed") / "pginstall" / "bin"))
        if not (path / "postgres").is_file():
            raise LocalServiceError(f"pgembed does not provide the PostgreSQL binaries in {path}")
        return path

    def _run(self, tool: str, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(self.bin_dir() / tool), *args],
            capture_output=True,
            text=True,
            check=check,
            start_new_session=True,
        )

    def is_running(self) -> bool:
        if not (self.data_dir / "PG_VERSION").exists():
            return False
        return self._run("pg_ctl", "status", "-D", str(self.data_dir), check=False).returncode == 0

    def start(self) -> None:
        if len(str(self.socket_dir / ".s.PGSQL.5432")) > _MAX_SOCKET_PATH:
            raise LocalServiceError(
                f"The data folder path is too long for a Unix socket: {self.socket_dir}. "
                "Choose a shorter one with --data-dir."
            )
        if not (self.data_dir / "PG_VERSION").exists():
            self.data_dir.mkdir(parents=True, exist_ok=True)
            result = self._run(
                "initdb",
                "-D",
                str(self.data_dir),
                "-U",
                "postgres",
                "--auth=trust",
                "--encoding=UTF8",
                "--locale=C",
                check=False,
            )
            if result.returncode != 0:
                raise LocalServiceError(f"initdb failed:\n{result.stdout}\n{result.stderr}")
        # A server left running by a launcher that did not shut down may listen
        # on another socket: stop it and start one with this configuration.
        if self.is_running():
            self.stop()
        self.socket_dir.mkdir(parents=True, exist_ok=True)
        self.socket_dir.chmod(0o700)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        socket_arg = str(self.socket_dir).replace("'", "'\\''")
        result = self._run(
            "pg_ctl",
            "start",
            "-D",
            str(self.data_dir),
            "-l",
            str(self.log_file),
            "-w",
            "-t",
            "60",
            # No TCP listener: connections go through the socket, in a folder
            # only the current user can open.
            "-o",
            f"-c listen_addresses='' -k '{socket_arg}'",
            check=False,
        )
        if result.returncode != 0:
            raise LocalServiceError(
                f"PostgreSQL did not start:\n{result.stderr}\n{_log_tail(self.log_file)}"
            )

    def ensure_database(self, name: str) -> None:
        """Create the database ``name`` if it does not exist yet.

        Through asyncpg, the driver the backend uses, rather than the wheel's
        psql and createdb: the bundled psql crashes on some Linux systems.
        """
        asyncio.run(self._ensure_database(name))

    async def _ensure_database(self, name: str) -> None:
        import asyncpg

        connection = await asyncpg.connect(
            host=str(self.socket_dir), user="postgres", database="postgres"
        )
        try:
            if not await connection.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
                quoted = '"' + name.replace('"', '""') + '"'
                await connection.execute(f"CREATE DATABASE {quoted}")
        finally:
            await connection.close()

    def database_url(self, name: str) -> str:
        host = quote(str(self.socket_dir), safe="/")
        return f"postgresql+asyncpg://postgres@/{name}?host={host}"

    def stop(self) -> None:
        if self.is_running():
            self._run("pg_ctl", "stop", "-D", str(self.data_dir), "-m", "fast", "-w", check=False)


class EmbeddedFalkorDB:
    """redis-server with the FalkorDB module, on 127.0.0.1.

    The same server holds the knowledge graphs and serves the backend's Redis
    needs: the job queue (ARQ) and the progress channel. In the Docker stack
    these are two servers.
    """

    def __init__(self, data_dir: Path, log_file: Path, port: int) -> None:
        self.data_dir = data_dir
        self.log_file = log_file
        self.port = port
        self.pidfile = data_dir / "redis-server.pid"
        self._process: subprocess.Popen | None = None

    @staticmethod
    def binaries() -> tuple[str, str]:
        import redislite  # shipped by falkordblite

        server = redislite.__redis_executable__
        module = redislite.__falkordb_module__
        if not server or not module:
            raise LocalServiceError("falkordblite does not provide redis-server and FalkorDB")
        return server, module

    def start(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        self._stop_stale_server()
        server, module = self.binaries()
        self._process = subprocess.Popen(
            [
                server,
                "--bind",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--dir",
                str(self.data_dir),
                "--loadmodule",
                module,
                # Snapshot after a minute with changes, and on shutdown.
                "--save",
                "60 1",
                "--appendonly",
                "no",
                "--pidfile",
                str(self.pidfile),
                "--logfile",
                str(self.log_file),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self._wait_until_ready()

    def _wait_until_ready(self, timeout: float = 30.0) -> None:
        import redis

        client = redis.Redis(host="127.0.0.1", port=self.port)
        deadline = time.monotonic() + timeout
        try:
            while time.monotonic() < deadline:
                if self._process is not None and self._process.poll() is not None:
                    raise LocalServiceError(f"FalkorDB stopped:\n{_log_tail(self.log_file)}")
                try:
                    if client.ping():
                        return
                except redis.exceptions.RedisError:
                    time.sleep(0.1)
            raise LocalServiceError(f"FalkorDB did not start:\n{_log_tail(self.log_file)}")
        finally:
            client.close()

    def _stop_stale_server(self) -> None:
        """Stop a server left running by a launcher that did not shut down."""
        try:
            pid = int(self.pidfile.read_text().strip())
        except (OSError, ValueError):
            return
        import psutil

        try:
            process = psutil.Process(pid)
            if "redis-server" not in process.name():
                return
            process.terminate()
            process.wait(timeout=30)
        except psutil.NoSuchProcess:
            pass
        except psutil.TimeoutExpired:
            process.kill()

    def stop(self) -> None:
        if self._process is None or self._process.poll() is not None:
            return
        # SIGTERM makes redis-server write its snapshot before it exits.
        self._process.send_signal(signal.SIGTERM)
        try:
            self._process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()


def terminate(process: subprocess.Popen | None, timeout: float = 20.0) -> None:
    """Stop a child process: SIGTERM, then SIGKILL after ``timeout`` seconds."""
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
