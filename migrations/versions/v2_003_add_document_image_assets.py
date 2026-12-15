"""Add document image assets table for V15.3 image-aware ingestion.

Revision ID: v2_003
Revises: v2_002
Create Date: 2026-03-04
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "v2_003"
down_revision = "v2_002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_image_assets",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("image_id", sa.String(length=64), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("image_index", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("chapter_id", sa.String(length=255), nullable=True),
        sa.Column("section_id", sa.String(length=255), nullable=True),
        sa.Column("heading", sa.String(length=1000), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("phash", sa.String(length=64), nullable=True),
        sa.Column("duplicate_of_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("occurrence_count", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("occurrences", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "decorative_candidate", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("minio_path", sa.String(length=1000), nullable=False),
        sa.Column("artifact_path", sa.String(length=1000), nullable=True),
        sa.Column(
            "mime_type",
            sa.String(length=100),
            server_default=sa.text("'image/png'"),
            nullable=False,
        ),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("analysis_model", sa.String(length=120), nullable=True),
        sa.Column("analysis_version", sa.String(length=40), nullable=True),
        sa.Column(
            "analysis_status",
            sa.String(length=20),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("analysis_confidence", sa.Float(), nullable=True),
        sa.Column("visual_type", sa.String(length=40), nullable=True),
        sa.Column("description_short", sa.Text(), nullable=True),
        sa.Column("description_detailed", sa.Text(), nullable=True),
        sa.Column("ocr_text", sa.Text(), nullable=True),
        sa.Column("candidate_entities", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("analysis_warnings", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("nearby_text_window", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["duplicate_of_id"], ["document_image_assets.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_doc_image_assets_document", "document_image_assets", ["document_id"], unique=False
    )
    op.create_index("idx_doc_image_assets_user", "document_image_assets", ["user_id"], unique=False)
    op.create_index(
        "idx_doc_image_assets_sha256", "document_image_assets", ["sha256"], unique=False
    )
    op.create_index(
        "idx_doc_image_assets_image_id", "document_image_assets", ["image_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("idx_doc_image_assets_image_id", table_name="document_image_assets")
    op.drop_index("idx_doc_image_assets_sha256", table_name="document_image_assets")
    op.drop_index("idx_doc_image_assets_user", table_name="document_image_assets")
    op.drop_index("idx_doc_image_assets_document", table_name="document_image_assets")
    op.drop_table("document_image_assets")
