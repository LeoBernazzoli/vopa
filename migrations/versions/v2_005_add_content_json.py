"""Add content_json JSONB column to material_modules and module_versions.

Revision ID: v2_005
Revises: v2_004
Create Date: 2026-03-06
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "v2_005"
down_revision = "v2_004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("material_modules", sa.Column("content_json", JSONB, nullable=True))
    op.add_column("module_versions", sa.Column("content_json", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("module_versions", "content_json")
    op.drop_column("material_modules", "content_json")
