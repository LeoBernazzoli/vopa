"""Add content_html column to material_modules and module_versions.

HTML becomes the primary editing/storage format. content_md is kept for
LLM generation and backward compatibility.

Revision ID: v2_004
Revises: v2_003
Create Date: 2026-03-05
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "v2_004"
down_revision = "v2_003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("material_modules", sa.Column("content_html", sa.Text(), nullable=True))
    op.add_column("module_versions", sa.Column("content_html", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("module_versions", "content_html")
    op.drop_column("material_modules", "content_html")
