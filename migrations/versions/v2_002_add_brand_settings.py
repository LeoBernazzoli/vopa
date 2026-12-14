"""Add brand_settings JSONB column to materials.

Revision ID: v2_002
Revises: v2_001
Create Date: 2026-03-04

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "v2_002"
down_revision = "v2_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "materials",
        sa.Column("brand_settings", postgresql.JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("materials", "brand_settings")
