"""Add canonical linkage fields and material_canonical_states table.

Revision ID: v2_006
Revises: v2_005
Create Date: 2026-03-09
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB

revision = "v2_006"
down_revision = "v2_005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("materials", sa.Column("ckb_id", sa.String(length=256), nullable=True))
    op.add_column("materials", sa.Column("package_id", sa.String(length=256), nullable=True))
    op.add_column("materials", sa.Column("blueprint_id", sa.String(length=256), nullable=True))
    op.create_index("idx_materials_ckb", "materials", ["ckb_id"])
    op.create_index("idx_materials_package", "materials", ["package_id"])

    op.add_column(
        "material_modules",
        sa.Column("canonical_module_id", sa.String(length=256), nullable=True),
    )
    op.create_index("idx_modules_canonical", "material_modules", ["canonical_module_id"])

    op.create_table(
        "material_canonical_states",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("material_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ckb_id", sa.String(length=256), nullable=False),
        sa.Column("course_config_json", JSONB, nullable=False),
        sa.Column("blueprint_json", JSONB, nullable=False),
        sa.Column("package_json", JSONB, nullable=False),
        sa.Column("package_id", sa.String(length=256), nullable=False),
        sa.Column("blueprint_id", sa.String(length=256), nullable=False),
        sa.Column("review_state", JSONB, nullable=True),
        sa.Column(
            "generation_engine",
            sa.String(length=100),
            server_default=sa.text("'v15_generation_service'"),
            nullable=False,
        ),
        sa.Column("package_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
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
        sa.ForeignKeyConstraint(["material_id"], ["materials.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("material_id"),
    )
    op.create_index(
        "idx_material_canonical_material",
        "material_canonical_states",
        ["material_id"],
    )
    op.create_index(
        "idx_material_canonical_ckb",
        "material_canonical_states",
        ["ckb_id"],
    )
    op.create_index(
        "idx_material_canonical_package",
        "material_canonical_states",
        ["package_id"],
    )


def downgrade() -> None:
    op.drop_index("idx_material_canonical_package", table_name="material_canonical_states")
    op.drop_index("idx_material_canonical_ckb", table_name="material_canonical_states")
    op.drop_index("idx_material_canonical_material", table_name="material_canonical_states")
    op.drop_table("material_canonical_states")

    op.drop_index("idx_modules_canonical", table_name="material_modules")
    op.drop_column("material_modules", "canonical_module_id")

    op.drop_index("idx_materials_package", table_name="materials")
    op.drop_index("idx_materials_ckb", table_name="materials")
    op.drop_column("materials", "blueprint_id")
    op.drop_column("materials", "package_id")
    op.drop_column("materials", "ckb_id")
