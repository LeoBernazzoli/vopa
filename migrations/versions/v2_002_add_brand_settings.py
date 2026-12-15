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
    # v2_001 already creates this column, so on an empty database it exists by
    # now; add it only to databases created before v2_001 included it.
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("materials")}
    if "brand_settings" in columns:
        return
    op.add_column(
        "materials",
        sa.Column("brand_settings", postgresql.JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("materials", "brand_settings")
