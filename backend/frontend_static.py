"""Serve the built frontend from the API, for the local runtime.

In the Docker stack nginx serves the frontend. The local runtime has no nginx,
so the API serves the Vite build itself: a path that names a file of the build
gets that file, and any other path outside /api gets index.html, so that the
React router can handle it.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException, status
from fastapi.responses import FileResponse


def mount_frontend(app: FastAPI, dist_dir: Path) -> None:
    """Add a catch-all route for the build in ``dist_dir``. Register it after the API routes."""
    dist_dir = dist_dir.resolve()
    index = dist_dir / "index.html"
    if not index.is_file():
        raise RuntimeError(f"No frontend build in {dist_dir}: index.html is missing")

    @app.get("/{path:path}", include_in_schema=False)
    async def frontend(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
        candidate = (dist_dir / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(dist_dir):
            return FileResponse(candidate)
        # index.html names the hashed asset files of the current build: never cache it.
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
