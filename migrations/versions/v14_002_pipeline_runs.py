"""V14 pipeline runs table - WS5 Phase 1 run metadata and serving policy.

Revision ID: v14_002
Revises: v14_001
Create Date: 2026-02-16
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "v14_002"
down_revision = "v14_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create v14_pipeline_runs table for WS5 Phase 1 metadata tracking."""
    op.create_table(
        "v14_pipeline_runs",
        # Run identification
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("ckb_id", sa.String(256), nullable=False, index=True),
        sa.Column("run_type", sa.String(50), nullable=False),  # ingestion, generation, full
        sa.Column("status", sa.String(50), nullable=False),  # running, completed, failed
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        # Ontology version tracking
        sa.Column("ontology_uri", sa.String(512), nullable=False),
        sa.Column("ontology_version", sa.String(50), nullable=False),
        sa.Column("ontology_classes_count", sa.Integer, nullable=False),
        sa.Column("ontology_relations_count", sa.Integer, nullable=False),
        # SHACL validation configuration (independent versioning)
        sa.Column("shacl_version", sa.String(50), nullable=False),
        sa.Column("shacl_shapes_hash", sa.String(64), nullable=False),  # SHA-256
        sa.Column("shacl_constraints_total", sa.Integer, nullable=False),
        sa.Column("shacl_blocking_constraints", sa.Integer, nullable=False),
        sa.Column("shacl_warning_constraints", sa.Integer, nullable=False),
        # Triple metrics
        sa.Column("triples_ingested", sa.Integer, server_default="0", nullable=False),
        sa.Column("triples_shacl_passed", sa.Integer, server_default="0", nullable=False),
        sa.Column("triples_shacl_failed", sa.Integer, server_default="0", nullable=False),
        sa.Column("triples_unknown", sa.Integer, server_default="0", nullable=False),
        # Breakdown by relation type (JSONB)
        sa.Column("triples_by_relation", postgresql.JSONB, server_default="{}", nullable=False),
        # Constraint violation breakdown (JSONB) - e.g., {"BC2": 5, "BC4": 2, "WC1": 10}
        sa.Column("violations_breakdown", postgresql.JSONB, server_default="{}", nullable=False),
        # Component versions (JSONB)
        sa.Column("component_versions", postgresql.JSONB, server_default="{}", nullable=False),
        # Phase 2 readiness flags (inactive in Phase 1)
        sa.Column("dual_mode_enabled", sa.Boolean, server_default="false", nullable=False),
        sa.Column("kill_switch_active", sa.Boolean, server_default="false", nullable=False),
        sa.Column("candidate_serving_enabled", sa.Boolean, server_default="false", nullable=False),
        # Full metadata JSON (extensibility)
        sa.Column("metadata_json", postgresql.JSONB, server_default="{}", nullable=False),
        # Audit timestamps
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # Create index on started_at for time-series queries
    op.create_index("idx_v14_pipeline_runs_started_at", "v14_pipeline_runs", ["started_at"])

    # Create index on status for filtering
    op.create_index("idx_v14_pipeline_runs_status", "v14_pipeline_runs", ["status"])


def downgrade() -> None:
    """Drop v14_pipeline_runs table."""
    op.drop_index("idx_v14_pipeline_runs_status", table_name="v14_pipeline_runs")
    op.drop_index("idx_v14_pipeline_runs_started_at", table_name="v14_pipeline_runs")
    op.drop_table("v14_pipeline_runs")
