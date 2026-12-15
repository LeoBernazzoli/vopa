"""Add persisted canonical project knowledge base metadata.

Revision ID: v2_008
Revises: v2_007
Create Date: 2026-03-09
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "v2_008"
down_revision = "v2_007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_knowledge_bases",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "project_id",
            UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ckb_id", sa.String(length=256), nullable=False),
        sa.Column(
            "status", sa.String(length=30), nullable=False, server_default=sa.text("'ready'")
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("storage_path", sa.String(length=1000), nullable=False),
        sa.Column("metadata_json", JSONB, nullable=False),
        sa.Column("document_ids", JSONB, nullable=True),
        sa.Column("graph_name", sa.String(length=255), nullable=True),
        sa.Column("ingestion_stats_json", JSONB, nullable=True),
        sa.UniqueConstraint("project_id"),
    )
    op.create_index("idx_project_knowledge_project", "project_knowledge_bases", ["project_id"])
    op.create_index("idx_project_knowledge_ckb", "project_knowledge_bases", ["ckb_id"])


def downgrade() -> None:
    op.drop_index("idx_project_knowledge_ckb", table_name="project_knowledge_bases")
    op.drop_index("idx_project_knowledge_project", table_name="project_knowledge_bases")
    op.drop_table("project_knowledge_bases")
