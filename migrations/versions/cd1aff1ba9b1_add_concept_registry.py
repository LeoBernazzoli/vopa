"""add_concept_registry

Revision ID: cd1aff1ba9b1
Revises: c2e845d0072a
Create Date: 2026-01-24 16:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "cd1aff1ba9b1"
down_revision: Union[str, Sequence[str], None] = "c2e845d0072a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create concept_registry table with pgvector support."""
    # Enable pgvector extension if not already enabled
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # Create concept_registry table
    op.create_table(
        "concept_registry",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("canonical_name", sa.String(500), nullable=False, unique=True),
        sa.Column(
            "aliases",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        # Note: embedding column added via raw SQL for pgvector VECTOR type
        # Granularity
        sa.Column("bloom_level", sa.Integer(), nullable=True),
        sa.Column("specificity_score", sa.Float(), nullable=True),
        # Hierarchy (self-referential)
        sa.Column(
            "parent_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("concept_registry.id", ondelete="SET NULL"),
            nullable=True,
        ),
        # Metadata
        sa.Column("frequency", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column(
            "source_documents",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        # Timestamps
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
        # Check constraints
        sa.CheckConstraint(
            "bloom_level IS NULL OR (bloom_level BETWEEN 1 AND 6)",
            name="ck_concept_registry_bloom_level",
        ),
        sa.CheckConstraint(
            "specificity_score IS NULL OR (specificity_score BETWEEN 0 AND 1)",
            name="ck_concept_registry_specificity_score",
        ),
    )

    # Add pgvector embedding column (VECTOR(3072) for OpenAI text-embedding-3-large)
    op.execute(
        """
        ALTER TABLE concept_registry
        ADD COLUMN embedding vector(3072)
        """
    )

    # Create indexes
    # Index on canonical_name for fast lookups
    op.create_index(
        "ix_concept_registry_canonical_name",
        "concept_registry",
        ["canonical_name"],
    )

    # Index on parent_id for hierarchy traversal
    op.create_index(
        "ix_concept_registry_parent_id",
        "concept_registry",
        ["parent_id"],
    )

    # Create IVFFlat index for embedding vector similarity search
    # Using cosine distance (vector_cosine_ops) with 100 lists for good performance
    # Note: IVFFlat requires the table to have some data before creating the index
    # for optimal performance, but we create it empty here for simplicity
    op.execute(
        """
        CREATE INDEX idx_concept_registry_embedding
        ON concept_registry
        USING ivfflat (embedding vector_cosine_ops)
        WITH (lists = 100)
        """
    )

    # Create GIN index for aliases JSONB for fast alias lookups
    op.execute(
        """
        CREATE INDEX idx_concept_registry_aliases
        ON concept_registry
        USING GIN (aliases)
        """
    )

    # Create trigger for updated_at auto-update (reuse existing function)
    op.execute(
        """
        CREATE TRIGGER update_concept_registry_updated_at
        BEFORE UPDATE ON concept_registry
        FOR EACH ROW
        EXECUTE FUNCTION update_updated_at_column();
        """
    )


def downgrade() -> None:
    """Drop concept_registry table and related objects."""
    # Drop trigger
    op.execute("DROP TRIGGER IF EXISTS update_concept_registry_updated_at ON concept_registry")

    # Drop indexes (will be dropped with table, but explicit for clarity)
    op.execute("DROP INDEX IF EXISTS idx_concept_registry_aliases")
    op.execute("DROP INDEX IF EXISTS idx_concept_registry_embedding")

    # Drop table (cascades indexes and constraints)
    op.drop_table("concept_registry")

    # Note: We do NOT drop the vector extension as other tables might use it
    # op.execute("DROP EXTENSION IF EXISTS vector")
