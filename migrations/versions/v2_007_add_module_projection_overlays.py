"""Add base projection and overlay fields to material_modules.

Revision ID: v2_007
Revises: v2_006
Create Date: 2026-03-09
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "v2_007"
down_revision = "v2_006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("material_modules", sa.Column("base_content_json", JSONB, nullable=True))
    op.add_column("material_modules", sa.Column("overlay_ops_json", JSONB, nullable=True))
    op.add_column(
        "material_modules",
        sa.Column("projection_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("material_modules", "projection_version")
    op.drop_column("material_modules", "overlay_ops_json")
    op.drop_column("material_modules", "base_content_json")
