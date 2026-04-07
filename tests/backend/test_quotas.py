"""Tests for the quota checking service."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from backend.models.quota import OrgQuota
from backend.services.quotas import (
    check_quota,
    decrement_quota,
    increment_quota,
)


class TestCheckQuota:
    async def test_no_quota_row_passes(self, db):
        """No OrgQuota row = no limits enforced."""
        await check_quota(db, "nonexistent-org", "documents")
        # Should not raise

    async def test_null_limit_means_unlimited(self, db):
        quota = OrgQuota(org_id="org-unlimited", max_documents=None)
        db.add(quota)
        await db.commit()

        await check_quota(db, "org-unlimited", "documents")
        # Should not raise

    async def test_under_limit_passes(self, db):
        quota = OrgQuota(
            org_id="org-ok",
            max_documents=100,
            current_documents=50,
        )
        db.add(quota)
        await db.commit()

        await check_quota(db, "org-ok", "documents")

    async def test_exceeded_raises_429(self, db):
        quota = OrgQuota(
            org_id="org-full",
            max_documents=10,
            current_documents=10,
        )
        db.add(quota)
        await db.commit()

        with pytest.raises(HTTPException) as exc_info:
            await check_quota(db, "org-full", "documents")
        assert exc_info.value.status_code == 429
        assert exc_info.value.detail["error"] == "quota_exceeded"

    async def test_exceeded_with_amount(self, db):
        quota = OrgQuota(
            org_id="org-almost-full",
            max_documents=10,
            current_documents=8,
        )
        db.add(quota)
        await db.commit()

        # Adding 2 → total 10, still OK
        await check_quota(db, "org-almost-full", "documents", amount=2)

        # Adding 3 → total 11, exceeds
        with pytest.raises(HTTPException) as exc_info:
            await check_quota(db, "org-almost-full", "documents", amount=3)
        assert exc_info.value.status_code == 429

    async def test_unknown_quota_type_raises(self, db):
        with pytest.raises(ValueError, match="Unknown quota type"):
            await check_quota(db, "org", "nonexistent_type")


class TestMonthlyReset:
    async def test_monthly_counters_reset(self, db):
        past = datetime.now(timezone.utc) - timedelta(days=1)
        quota = OrgQuota(
            org_id="org-reset",
            max_generations_per_month=100,
            current_generations_this_month=99,
            month_reset_at=past,
        )
        db.add(quota)
        await db.commit()

        # Should reset counters and NOT raise
        await check_quota(db, "org-reset", "generations_month")
        await db.refresh(quota)
        assert quota.current_generations_this_month == 0

    async def test_no_reset_before_date(self, db):
        future = datetime.now(timezone.utc) + timedelta(days=30)
        quota = OrgQuota(
            org_id="org-no-reset",
            max_generations_per_month=10,
            current_generations_this_month=10,
            month_reset_at=future,
        )
        db.add(quota)
        await db.commit()

        with pytest.raises(HTTPException):
            await check_quota(db, "org-no-reset", "generations_month")


class TestIncrementQuota:
    async def test_increment(self, db):
        quota = OrgQuota(
            org_id="org-inc",
            current_documents=5,
        )
        db.add(quota)
        await db.commit()

        await increment_quota(db, "org-inc", "documents")
        await db.refresh(quota)
        assert quota.current_documents == 6

    async def test_increment_amount(self, db):
        quota = OrgQuota(
            org_id="org-inc2",
            current_documents=5,
        )
        db.add(quota)
        await db.commit()

        await increment_quota(db, "org-inc2", "documents", amount=3)
        await db.refresh(quota)
        assert quota.current_documents == 8

    async def test_increment_missing_org_is_noop(self, db):
        await increment_quota(db, "nonexistent-org", "documents")


class TestDecrementQuota:
    async def test_decrement(self, db):
        quota = OrgQuota(
            org_id="org-dec",
            current_documents=5,
        )
        db.add(quota)
        await db.commit()

        await decrement_quota(db, "org-dec", "documents")
        await db.refresh(quota)
        assert quota.current_documents == 4

    async def test_decrement_does_not_go_below_zero(self, db):
        quota = OrgQuota(
            org_id="org-dec-zero",
            current_documents=0,
        )
        db.add(quota)
        await db.commit()

        await decrement_quota(db, "org-dec-zero", "documents")
        await db.refresh(quota)
        assert quota.current_documents == 0
