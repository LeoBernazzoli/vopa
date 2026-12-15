"""Serve files of the local object store through signed URLs.

Mounted only when STORAGE_BACKEND=local. A URL is valid while its signature
matches and it has not expired, as with S3 presigned URLs, so the route needs no
session: images and downloads work the way they do with MinIO.
"""

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import FileResponse

from backend.dependencies import MinIO
from backend.services.local_object_store import LOCAL_FILES_ROUTE, LocalObjectStore

router = APIRouter(prefix=LOCAL_FILES_ROUTE, tags=["local-files"])


@router.get("/{bucket_name}/{object_name:path}", include_in_schema=False)
async def get_local_file(
    bucket_name: str, object_name: str, request: Request, store: MinIO
) -> FileResponse:
    if not isinstance(store, LocalObjectStore):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    try:
        path, headers = store.resolve_presigned(
            bucket_name, object_name, dict(request.query_params)
        )
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or expired link"
        ) from exc
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found") from exc
    media_type = headers.pop("Content-Type")
    # Stored files come from users and share the app's origin here, unlike S3
    # URLs. A file that can run script, such as HTML or SVG, would run it as the
    # app, so it is served in a sandbox: an opaque origin, no scripts. PDFs are
    # left out because browsers do not display a PDF in a sandboxed document.
    if media_type.split(";")[0].strip().lower() != "application/pdf":
        headers["Content-Security-Policy"] = "sandbox"
    return FileResponse(path, media_type=media_type, headers=headers)
