"""FastAPI dependency for quota enforcement.

Usage in routes:

    @router.post("/upload", dependencies=[Depends(QuotaCheck("documents"))])
    async def upload_document(...):
        ...

Or as a parameter dependency:

    async def upload_document(
        _quota: None = Depends(QuotaCheck("documents")),
        ...
    ):
        ...
"""

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.dependencies import get_current_user, get_db
from backend.models.user import User
from backend.services.quotas import check_quota


class QuotaCheck:
    """Callable FastAPI dependency that checks a specific quota type.

    Raises HTTPException(429) if the quota is exceeded for the
    current user's organisation.
    """

    def __init__(self, quota_type: str, *, amount: int = 1) -> None:
        self.quota_type = quota_type
        self.amount = amount

    async def __call__(
        self,
        request: Request,
        db: AsyncSession = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> None:
        org_id = user.zitadel_org_id
        if org_id is None:
            # No org → no quota enforcement
            return
        await check_quota(db, org_id, self.quota_type, amount=self.amount)
