"""Add users.deleted_at, which the User model maps but no migration created.

Revision ID: v2_010
Revises: v2_009
Create Date: 2026-12-15

On a database built only from migrations, every query that loads a user
failed with "column users.deleted_at does not exist". Databases where the
column was added by hand keep it as it is.
"""

import sqlalchemy as sa
from alembic import op

revision = "v2_010"
down_revision = "v2_009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("users")}
    if "deleted_at" in columns:
        return
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "deleted_at")
