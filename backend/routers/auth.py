"""Auth routes — OIDC callback helpers.

Primary auth flow is handled by Zitadel hosted login page.
These endpoints support the frontend token exchange.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/callback")
async def auth_callback():
    """Frontend sends authorization code, exchanges for tokens.

    In practice the frontend handles the PKCE flow directly with Zitadel.
    This endpoint exists as a fallback for server-side token exchange if needed.
    """
    # Token exchange is typically handled client-side with PKCE.
    # This is a placeholder for any server-side callback logic.
    return {"detail": "Token exchange handled client-side via PKCE"}


@router.post("/logout")
async def logout():
    """Invalidate session / clear server-side state if any."""
    return {"detail": "Logged out"}


@router.post("/refresh")
async def refresh_token():
    """Refresh access token using refresh_token cookie.

    The frontend Axios interceptor calls this when the access_token expires.
    """
    # Placeholder — actual refresh is done client-side against Zitadel.
    return {"detail": "Token refresh handled client-side"}
