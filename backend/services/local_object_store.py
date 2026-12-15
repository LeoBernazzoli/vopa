"""Object storage in a folder on disk, for the local runtime.

``LocalObjectStore`` implements the part of the ``miniopy_async.Minio`` client
that VOPA calls, with the same method names and arguments, so the storage code
runs unchanged against a folder instead of an S3 server. Each bucket is a
subfolder of the root folder, and each object a file inside it.

Presigned URLs point at the API's ``/api/v1/local-files`` route. Like S3
presigned URLs they carry an expiry time and an HMAC signature, so the route
serves a file without a session, and only while the URL is valid.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import mimetypes
import os
import re
import tempfile
import time
from collections.abc import AsyncIterator, Generator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import quote, urlencode

LOCAL_FILES_ROUTE = "/api/v1/local-files"

# Response headers a presigned URL may set, as with S3 presigned URLs.
RESPONSE_HEADER_PARAMS = {
    "response-content-disposition": "Content-Disposition",
    "response-content-type": "Content-Type",
}

_BUCKET_NAME = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
# Prefix of the temporary file an upload writes before it is renamed into place.
_UPLOAD_PREFIX = ".upload-"


class _Done:
    """Awaitable no-op, so ``close()`` works whether or not the caller awaits it."""

    def __await__(self) -> Generator[Any, None, None]:
        return iter(())


@dataclass(frozen=True)
class LocalObjectWriteResult:
    bucket_name: str
    object_name: str
    etag: str


@dataclass(frozen=True)
class LocalObject:
    """One entry of ``list_objects``, with the attributes VOPA reads."""

    bucket_name: str
    object_name: str
    size: int
    last_modified: datetime | None
    is_dir: bool = False


class LocalObjectResponse:
    """What ``get_object`` returns: the object's bytes, read like an HTTP response."""

    def __init__(self, data: bytes, content_type: str) -> None:
        self._data = data
        self.headers = {"Content-Type": content_type, "Content-Length": str(len(data))}
        self.status = 200

    async def read(self) -> bytes:
        return self._data

    def close(self) -> _Done:
        return _Done()

    def release(self) -> _Done:
        return _Done()

    def release_conn(self) -> _Done:
        return _Done()


class LocalObjectStore:
    """A folder that answers the MinIO client calls VOPA makes."""

    def __init__(self, root: Path | str, *, public_url: str, signing_key: str) -> None:
        if not signing_key:
            raise ValueError("Local storage needs LOCAL_STORAGE_SIGNING_KEY to sign file URLs")
        self.root = Path(root).expanduser().resolve()
        self.public_url = public_url.rstrip("/")
        self._key = signing_key.encode("utf-8")

    # ----- buckets -----

    async def bucket_exists(self, bucket_name: str) -> bool:
        return self._bucket_path(bucket_name).is_dir()

    async def make_bucket(
        self, bucket_name: str, location: str | None = None, object_lock: bool = False
    ) -> None:
        self._bucket_path(bucket_name).mkdir(parents=True, exist_ok=True)

    # ----- objects -----

    async def put_object(
        self,
        bucket_name: str,
        object_name: str,
        data: BinaryIO,
        length: int,
        content_type: str = "application/octet-stream",
        metadata: dict[str, Any] | None = None,
        **_: Any,
    ) -> LocalObjectWriteResult:
        path = self.object_path(bucket_name, object_name)
        payload = data.read() if length < 0 else data.read(length)
        await asyncio.to_thread(_write_atomically, path, payload)
        return LocalObjectWriteResult(
            bucket_name=bucket_name,
            object_name=object_name,
            etag=hashlib.md5(payload, usedforsecurity=False).hexdigest(),
        )

    async def get_object(
        self,
        bucket_name: str,
        object_name: str,
        offset: int = 0,
        length: int = 0,
        **_: Any,
    ) -> LocalObjectResponse:
        path = self.object_path(bucket_name, object_name)
        data = await asyncio.to_thread(path.read_bytes)
        if offset or length:
            data = data[offset : offset + length] if length else data[offset:]
        return LocalObjectResponse(data, guess_content_type(object_name))

    async def remove_object(
        self, bucket_name: str, object_name: str, version_id: str | None = None
    ) -> None:
        # Like S3, deleting an object that does not exist is not an error.
        path = self.object_path(bucket_name, object_name)
        await asyncio.to_thread(_remove_and_prune, path, self._bucket_path(bucket_name))

    def list_objects(
        self,
        bucket_name: str,
        prefix: str | None = None,
        recursive: bool = False,
        **_: Any,
    ) -> AsyncIterator[LocalObject]:
        return self._list_objects(bucket_name, prefix or "", recursive)

    async def _list_objects(
        self, bucket_name: str, prefix: str, recursive: bool
    ) -> AsyncIterator[LocalObject]:
        bucket = self._bucket_path(bucket_name)
        if not bucket.is_dir():
            return
        names = sorted(
            path.relative_to(bucket).as_posix()
            for path in bucket.rglob("*")
            if path.is_file() and not path.name.startswith(_UPLOAD_PREFIX)
        )
        seen_dirs: set[str] = set()
        for name in names:
            if not name.startswith(prefix):
                continue
            rest = name[len(prefix) :]
            if not recursive and "/" in rest:
                directory = prefix + rest.split("/", 1)[0] + "/"
                if directory not in seen_dirs:
                    seen_dirs.add(directory)
                    yield LocalObject(bucket_name, directory, 0, None, is_dir=True)
                continue
            stat = (bucket / name).stat()
            yield LocalObject(
                bucket_name=bucket_name,
                object_name=name,
                size=stat.st_size,
                last_modified=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
            )

    # ----- signed URLs -----

    async def presigned_get_object(
        self,
        bucket_name: str,
        object_name: str,
        expires: timedelta = timedelta(days=7),
        response_headers: dict[str, str] | None = None,
        **_: Any,
    ) -> str:
        self.object_path(bucket_name, object_name)  # reject invalid names early
        params = {
            key: value
            for key, value in (response_headers or {}).items()
            if key in RESPONSE_HEADER_PARAMS
        }
        params["expires"] = str(int(time.time() + expires.total_seconds()))
        params["signature"] = self._sign(bucket_name, object_name, params)
        return (
            f"{self.public_url}{LOCAL_FILES_ROUTE}/{bucket_name}/"
            f"{quote(object_name, safe='/')}?{urlencode(params)}"
        )

    def resolve_presigned(
        self, bucket_name: str, object_name: str, query: dict[str, str]
    ) -> tuple[Path, dict[str, str]]:
        """Check a presigned URL; return the file and the response headers it sets.

        Raises PermissionError when the signature is wrong or the URL has expired,
        and FileNotFoundError when the object does not exist.
        """
        params = {key: value for key, value in query.items() if key in RESPONSE_HEADER_PARAMS}
        expires = query.get("expires", "")
        params["expires"] = expires
        expected = self._sign(bucket_name, object_name, params)
        if not hmac.compare_digest(expected, query.get("signature", "")):
            raise PermissionError("Invalid signature")
        if not expires.isdigit() or int(expires) < time.time():
            raise PermissionError("Expired URL")
        path = self.object_path(bucket_name, object_name)
        if not path.is_file():
            raise FileNotFoundError(object_name)
        headers = {"Content-Type": guess_content_type(object_name)}
        for key, header in RESPONSE_HEADER_PARAMS.items():
            if key in params:
                headers[header] = params[key]
        return path, headers

    # ----- paths -----

    def object_path(self, bucket_name: str, object_name: str) -> Path:
        """The file that holds an object. Rejects names that would leave the bucket."""
        parts = object_name.split("/")
        if (
            not object_name
            or "\\" in object_name
            or "\x00" in object_name
            or any(part in ("", ".", "..") for part in parts)
        ):
            raise ValueError(f"Invalid object name: {object_name!r}")
        return self._bucket_path(bucket_name).joinpath(*parts)

    def _bucket_path(self, bucket_name: str) -> Path:
        if not _BUCKET_NAME.match(bucket_name):
            raise ValueError(f"Invalid bucket name: {bucket_name!r}")
        return self.root / bucket_name

    def _sign(self, bucket_name: str, object_name: str, params: dict[str, str]) -> str:
        message = "\n".join(
            [bucket_name, object_name, *(f"{key}={params[key]}" for key in sorted(params))]
        )
        return hmac.new(self._key, message.encode("utf-8"), hashlib.sha256).hexdigest()


def guess_content_type(object_name: str) -> str:
    """Content type from the file extension; the store keeps no other metadata."""
    content_type, _ = mimetypes.guess_type(object_name)
    return content_type or "application/octet-stream"


def _write_atomically(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=_UPLOAD_PREFIX)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _remove_and_prune(path: Path, bucket: Path) -> None:
    path.unlink(missing_ok=True)
    parent = path.parent
    while parent != bucket and bucket in parent.parents:
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent
