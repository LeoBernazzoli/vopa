"""OIDC Bearer token verification middleware for Zitadel."""

import logging
import time
from datetime import UTC, datetime

import httpx
from fastapi import Request, status
from fastapi.responses import JSONResponse
from jose import JWTError, jwt
from sqlalchemy import select
from starlette.middleware.base import BaseHTTPMiddleware

from backend.config import get_settings
from backend.database import async_session_factory
from backend.models.user import User
from backend.services.local_object_store import LOCAL_FILES_ROUTE

logger = logging.getLogger(__name__)

# Paths that do not require authentication
PUBLIC_PATHS: set[str] = {
    "/health",
    "/docs",
    "/openapi.json",
    "/redoc",
}

# Signed file URLs of the local object store: the signature authorizes the
# request, as with S3 presigned URLs, so <img> tags and downloads need no token.
PUBLIC_PATH_PREFIXES: tuple[str, ...] = (f"{LOCAL_FILES_ROUTE}/",)


class OIDCAuthMiddleware(BaseHTTPMiddleware):
    """Verify Zitadel JWT, extract user info, create user on first login."""

    def __init__(self, app):
        super().__init__(app)
        self._jwks: dict | None = None
        self._jwks_fetched_at: float = 0.0

    # ----- JWKS cache -----

    async def _get_jwks(self) -> dict:
        settings = get_settings()
        now = time.monotonic()
        if self._jwks and (now - self._jwks_fetched_at) < settings.zitadel_jwks_cache_ttl:
            return self._jwks

        async with httpx.AsyncClient() as client:
            resp = await client.get(settings.effective_jwks_url, timeout=10)
            resp.raise_for_status()
            self._jwks = resp.json()
            self._jwks_fetched_at = now
            logger.info("Refreshed JWKS from %s", settings.effective_jwks_url)
            return self._jwks

    # ----- Token verification -----

    async def _verify_token(self, token: str) -> dict:
        settings = get_settings()
        jwks = await self._get_jwks()

        # Decode header to pick the right key
        unverified_header = jwt.get_unverified_header(token)
        kid = unverified_header.get("kid")

        rsa_key: dict = {}
        for key in jwks.get("keys", []):
            if key.get("kid") == kid:
                rsa_key = key
                break

        if not rsa_key:
            raise JWTError(f"No matching key found for kid={kid}")

        payload = jwt.decode(
            token,
            rsa_key,
            algorithms=["RS256"],
            audience=settings.zitadel_audience,
            issuer=settings.zitadel_issuer,
        )
        return payload

    # ----- Get or create user -----

    async def _get_or_create_user(self, claims: dict) -> User:
        zitadel_user_id = claims["sub"]
        email = claims.get("email", "")
        org_id = claims.get("urn:zitadel:iam:org:id", claims.get("org_id"))
        name = claims.get("given_name", "")
        surname = claims.get("family_name", "")

        async with async_session_factory() as session:
            stmt = select(User).where(User.zitadel_user_id == zitadel_user_id)
            result = await session.execute(stmt)
            user = result.scalar_one_or_none()

            if user is None:
                user = User(
                    zitadel_user_id=zitadel_user_id,
                    zitadel_org_id=org_id,
                    email=email,
                    name=name,
                    surname=surname,
                    last_login_at=datetime.now(UTC),
                )
                session.add(user)
                await session.commit()
                await session.refresh(user)
                logger.info("Created new user %s (%s)", user.id, email)
            else:
                user.last_login_at = datetime.now(UTC)
                if org_id:
                    user.zitadel_org_id = org_id
                await session.commit()
                await session.refresh(user)

            return user

    # ----- Middleware dispatch -----

    async def dispatch(self, request: Request, call_next):
        settings = get_settings()

        # Skip auth for public paths and OPTIONS (CORS preflight)
        path = request.url.path
        if (
            path in PUBLIC_PATHS
            or path.startswith(PUBLIC_PATH_PREFIXES)
            or request.method == "OPTIONS"
        ):
            return await call_next(request)

        # Files of the built frontend, when the API serves it (local runtime)
        if settings.frontend_dist_dir and not path.startswith("/api/"):
            return await call_next(request)

        if settings.local_public_runtime:
            return await call_next(request)

        auth_header = request.headers.get("authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": "Missing or invalid Authorization header"},
                headers={"WWW-Authenticate": "Bearer"},
            )

        token = auth_header[7:]  # strip "Bearer "

        try:
            claims = await self._verify_token(token)
        except JWTError as exc:
            logger.warning("JWT verification failed: %s", exc)
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": "Invalid or expired token"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        except httpx.HTTPError as exc:
            logger.error("Failed to fetch JWKS: %s", exc)
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"detail": "Authentication service unavailable"},
            )

        try:
            user = await self._get_or_create_user(claims)
        except Exception:
            logger.exception("Failed to get/create user from token claims")
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={"detail": "User provisioning failed"},
            )

        request.state.current_user = user
        return await call_next(request)
