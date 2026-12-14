"""Add first-class note overlay fields to module projections and versions.

Revision ID: v2_009
Revises: v2_008
Create Date: 2026-03-09
"""

import sqlalchemy as sa
from alembic import op

revision = "v2_009"
down_revision = "v2_008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("material_modules", sa.Column("base_notes_md", sa.Text(), nullable=True))
    op.add_column("material_modules", sa.Column("base_speaker_notes_md", sa.Text(), nullable=True))
    op.add_column("material_modules", sa.Column("speaker_notes_md", sa.Text(), nullable=True))
    op.add_column("module_versions", sa.Column("speaker_notes_md", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("module_versions", "speaker_notes_md")
    op.drop_column("material_modules", "speaker_notes_md")
    op.drop_column("material_modules", "base_speaker_notes_md")
    op.drop_column("material_modules", "base_notes_md")
