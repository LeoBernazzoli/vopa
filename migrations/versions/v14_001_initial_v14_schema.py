"""V14 initial schema - CKB, config, blueprint, runtime, progress tables.

Revision ID: v14_001
Revises: cd1aff1ba9b1
Create Date: 2026-02-09
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "v14_001"
down_revision = "cd1aff1ba9b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- CKB: Documents ---
    op.create_table(
        "v14_documents",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("source_path", sa.String(1024), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("doc_format", sa.String(50), nullable=False),
        sa.Column("language", sa.String(10), server_default="it", nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False, index=True),
        sa.Column("status", sa.String(50), server_default="pending", nullable=False),
        sa.Column("uploaded_by", sa.String(256), server_default="", nullable=False),
        sa.Column("raw_text", sa.Text, nullable=True),
        sa.Column("metadata_json", postgresql.JSONB, server_default="{}", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- CKB: Entities ---
    op.create_table(
        "v14_entities",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("canonical_name", sa.String(512), nullable=False, unique=True, index=True),
        sa.Column("entity_type", sa.String(50), nullable=False, index=True),
        sa.Column("definition", sa.Text, nullable=True),
        sa.Column("aliases", postgresql.JSONB, server_default="[]", nullable=False),
        sa.Column(
            "first_document_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_documents.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("metadata_json", postgresql.JSONB, server_default="{}", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- CKB: Entity Sources ---
    op.create_table(
        "v14_entity_sources",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column(
            "entity_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_entities.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "document_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_documents.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("chunk_id", postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("extraction_method", sa.String(100), server_default="rule_based", nullable=False),
        sa.Column("confidence", sa.Float, server_default="1.0", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- CKB: Relations ---
    op.create_table(
        "v14_relations",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column(
            "source_entity_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_entities.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "target_entity_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_entities.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("relation_type", sa.String(50), nullable=False, index=True),
        sa.Column("strength", sa.String(50), server_default="medium", nullable=False),
        sa.Column("evidence_chunk_id", postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB, server_default="{}", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- CKB: Chunks ---
    op.create_table(
        "v14_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column(
            "document_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_documents.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("section_title", sa.String(512), nullable=True),
        sa.Column("sequence_in_document", sa.Integer, server_default="0", nullable=False),
        sa.Column("token_count", sa.Integer, server_default="0", nullable=False),
        sa.Column("entity_ids", postgresql.JSONB, server_default="[]", nullable=False),
        sa.Column("metadata_json", postgresql.JSONB, server_default="{}", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- CKB: Hierarchy Nodes ---
    op.create_table(
        "v14_hierarchy_nodes",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column(
            "entity_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_entities.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
            index=True,
        ),
        sa.Column(
            "parent_entity_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_entities.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("hierarchy_type", sa.String(50), server_default="topic", nullable=False),
        sa.Column("depth", sa.Integer, server_default="0", nullable=False),
        sa.Column("metadata_json", postgresql.JSONB, server_default="{}", nullable=False),
    )

    # --- Course Config ---
    op.create_table(
        "v14_course_configs",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("language", sa.String(10), server_default="it", nullable=False),
        sa.Column("status", sa.String(50), server_default="draft", nullable=False),
        sa.Column("config_json", postgresql.JSONB, nullable=False),
        sa.Column("created_by", sa.String(256), server_default="", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- Blueprints ---
    op.create_table(
        "v14_blueprints",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column(
            "course_config_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_course_configs.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("status", sa.String(50), server_default="pending_review", nullable=False),
        sa.Column("estimated_duration_minutes", sa.Integer, server_default="0", nullable=False),
        sa.Column("modules_json", postgresql.JSONB, server_default="[]", nullable=False),
        sa.Column("course_arc_json", postgresql.JSONB, server_default="{}", nullable=False),
        sa.Column("resolved_scope_json", postgresql.JSONB, server_default="{}", nullable=False),
        sa.Column("review_notes", sa.Text, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- Runtime Packages ---
    op.create_table(
        "v14_runtime_packages",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column(
            "course_config_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_course_configs.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "blueprint_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_blueprints.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("version", sa.String(50), server_default="1.0", nullable=False),
        sa.Column("metadata_json", postgresql.JSONB, nullable=False),
        sa.Column("learner_context_json", postgresql.JSONB, nullable=False),
        sa.Column("agent_system_prompt", sa.Text, nullable=False),
        sa.Column("glossary_json", postgresql.JSONB, server_default="[]", nullable=False),
        sa.Column("opening_json", postgresql.JSONB, nullable=False),
        sa.Column("closing_json", postgresql.JSONB, nullable=False),
        sa.Column("modules_json", postgresql.JSONB, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- Learner Progress ---
    op.create_table(
        "v14_learner_progress",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("learner_id", sa.String(256), nullable=False, index=True),
        sa.Column(
            "runtime_package_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("v14_runtime_packages.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("status", sa.String(50), server_default="not_started", nullable=False),
        sa.Column("current_module_index", sa.Integer, server_default="0", nullable=False),
        sa.Column("current_beat_index", sa.Integer, server_default="0", nullable=False),
        sa.Column("modules_progress_json", postgresql.JSONB, server_default="[]", nullable=False),
        sa.Column("overall_score", sa.Float, nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("v14_learner_progress")
    op.drop_table("v14_runtime_packages")
    op.drop_table("v14_blueprints")
    op.drop_table("v14_course_configs")
    op.drop_table("v14_hierarchy_nodes")
    op.drop_table("v14_chunks")
    op.drop_table("v14_relations")
    op.drop_table("v14_entity_sources")
    op.drop_table("v14_entities")
    op.drop_table("v14_documents")
