"""Initial VOPA v2 schema — 15 tables.

Revision ID: v2_001
Revises:
Create Date: 2026-03-02

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "v2_001"
down_revision = None
branch_labels = ("v2",)
depends_on = None


def upgrade() -> None:
    # ── USERS ──
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("zitadel_user_id", sa.String(255), nullable=False),
        sa.Column("zitadel_org_id", sa.String(255), nullable=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("name", sa.String(100), nullable=True),
        sa.Column("surname", sa.String(100), nullable=True),
        sa.Column("company", sa.String(200), nullable=True),
        sa.Column("avatar_url", sa.String(1000), nullable=True),
        sa.Column("role", sa.String(20), server_default=sa.text("'user'"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("zitadel_user_id"),
        sa.UniqueConstraint("email"),
    )
    op.create_index("idx_users_org", "users", ["zitadel_org_id"])

    # ── USER PREFERENCES ──
    op.create_table(
        "user_preferences",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("language", sa.String(10), server_default=sa.text("'it'"), nullable=False),
        sa.Column("default_audience", sa.String(50), nullable=True),
        sa.Column("default_tone", sa.String(50), nullable=True),
        sa.Column("default_level", sa.String(50), nullable=True),
        sa.Column("ui_theme", sa.String(20), server_default=sa.text("'light'"), nullable=False),
        sa.Column(
            "notifications_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "preferences_json",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )

    # ── DOCUMENTS ──
    op.create_table(
        "documents",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.String(255), nullable=True),
        sa.Column("filename", sa.String(500), nullable=False),
        sa.Column("original_filename", sa.String(500), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("minio_path", sa.String(1000), nullable=False),
        sa.Column("status", sa.String(20), server_default=sa.text("'uploaded'"), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("falkordb_graph_id", sa.String(100), nullable=True),
        sa.Column("entity_count", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column("relation_count", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column("chunk_count", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column("image_count", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column("classification", postgresql.JSONB(), nullable=True),
        sa.Column("detected_language", sa.String(10), nullable=True),
        sa.Column(
            "search_language", sa.String(20), server_default=sa.text("'simple'"), nullable=True
        ),
        sa.Column("pipeline_version", sa.String(20), nullable=True),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
        sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("search_vector", postgresql.TSVECTOR(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_documents_user", "documents", ["user_id"])
    op.create_index("idx_documents_org", "documents", ["org_id"])
    op.create_index("idx_documents_status", "documents", ["status"])
    op.create_index("idx_documents_search", "documents", ["search_vector"], postgresql_using="gin")

    # ── PROJECTS ──
    op.create_table(
        "projects",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.String(255), nullable=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("cover_image_url", sa.String(1000), nullable=True),
        sa.Column("document_count", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column("material_count", sa.Integer(), server_default=sa.text("0"), nullable=True),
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
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_projects_user", "projects", ["user_id"])
    op.create_index("idx_projects_org", "projects", ["org_id"])

    # ── PROJECT_DOCUMENTS (N:N) ──
    op.create_table(
        "project_documents",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("project_id", "document_id"),
    )

    # ── MATERIALS ──  (created before chat_sessions because chat_sessions references materials)
    op.create_table(
        "materials",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.String(255), nullable=True),
        sa.Column("material_type", sa.String(50), nullable=False),
        sa.Column("title", sa.String(500), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(30), server_default=sa.text("'pending'"), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("coverage_score", sa.Float(), nullable=True),
        sa.Column("coverage_report", postgresql.JSONB(), nullable=True),
        sa.Column("proposed_structure", postgresql.JSONB(), nullable=True),
        sa.Column("module_count", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column("total_duration_minutes", sa.Integer(), nullable=True),
        sa.Column("chat_session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "source_document_ids", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), nullable=True
        ),
        sa.Column(
            "layout_preset", sa.String(50), server_default=sa.text("'editorial'"), nullable=True
        ),
        sa.Column(
            "search_language", sa.String(20), server_default=sa.text("'simple'"), nullable=True
        ),
        sa.Column("generation_stats", postgresql.JSONB(), nullable=True),
        sa.Column("brand_settings", postgresql.JSONB(), nullable=True),
        sa.Column("search_vector", postgresql.TSVECTOR(), nullable=True),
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
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_materials_project", "materials", ["project_id"])
    op.create_index("idx_materials_user", "materials", ["user_id"])
    op.create_index("idx_materials_type", "materials", ["material_type"])
    op.create_index("idx_materials_search", "materials", ["search_vector"], postgresql_using="gin")

    # ── CHAT SESSIONS ──
    op.create_table(
        "chat_sessions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(500), nullable=True),
        sa.Column(
            "session_type", sa.String(30), server_default=sa.text("'general'"), nullable=True
        ),
        sa.Column("config_state", postgresql.JSONB(), nullable=True),
        sa.Column("config_status", sa.String(20), nullable=True),
        sa.Column("material_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("message_count", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["material_id"], ["materials.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_chat_sessions_project", "chat_sessions", ["project_id"])
    op.create_index(
        "idx_chat_sessions_config",
        "chat_sessions",
        ["project_id", "session_type"],
        postgresql_where=sa.text("session_type = 'configuration'"),
    )

    # Now add the deferred FK from materials → chat_sessions
    op.create_foreign_key(
        "fk_materials_chat_session",
        "materials",
        "chat_sessions",
        ["chat_session_id"],
        ["id"],
    )

    # ── CHAT MESSAGES ──
    op.create_table(
        "chat_messages",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("message_type", sa.String(30), server_default=sa.text("'text'"), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.ForeignKeyConstraint(["session_id"], ["chat_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_chat_messages_session", "chat_messages", ["session_id", "created_at"])

    # ── MATERIAL MODULES ──
    op.create_table(
        "material_modules",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("material_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("content_md", sa.Text(), nullable=True),
        sa.Column("notes_md", sa.Text(), nullable=True),
        sa.Column("assessment", postgresql.JSONB(), nullable=True),
        sa.Column("source_entity_ids", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("source_chunk_ids", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("bloom_level", sa.String(30), nullable=True),
        sa.Column(
            "is_manually_edited", sa.Boolean(), server_default=sa.text("false"), nullable=True
        ),
        sa.Column("search_vector", postgresql.TSVECTOR(), nullable=True),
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
    )
    op.create_index("idx_modules_material", "material_modules", ["material_id", "order_index"])
    op.create_index(
        "idx_modules_search", "material_modules", ["search_vector"], postgresql_using="gin"
    )

    # ── MODULE VERSIONS ──
    op.create_table(
        "module_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("module_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(30), nullable=False),
        sa.Column("content_md", sa.Text(), nullable=True),
        sa.Column("notes_md", sa.Text(), nullable=True),
        sa.Column("assessment", postgresql.JSONB(), nullable=True),
        sa.Column("restored_from", sa.Integer(), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.ForeignKeyConstraint(["module_id"], ["material_modules.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_versions_module", "module_versions", ["module_id", "version_number"])
    op.create_index(
        "idx_versions_ai",
        "module_versions",
        ["module_id"],
        postgresql_where=sa.text("source IN ('ai', 'ai_regenerate')"),
    )

    # ── EXPORTS ──
    op.create_table(
        "exports",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("material_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("format", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default=sa.text("'pending'"), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("minio_path", sa.String(1000), nullable=True),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("download_count", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["material_id"], ["materials.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_exports_material", "exports", ["material_id"])

    # ── JOBS ──
    op.create_table(
        "jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_type", sa.String(50), nullable=False),
        sa.Column("status", sa.String(20), server_default=sa.text("'queued'"), nullable=True),
        sa.Column("progress", sa.Float(), server_default=sa.text("0"), nullable=True),
        sa.Column("current_step", sa.String(100), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("material_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("export_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "queued_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["material_id"], ["materials.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["export_id"], ["exports.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_jobs_user", "jobs", ["user_id", "status"])
    op.create_index(
        "idx_jobs_status",
        "jobs",
        ["status"],
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )

    # ── AI IMAGES ──
    op.create_table(
        "ai_images",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("style", sa.String(50), nullable=True),
        sa.Column("minio_path", sa.String(1000), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("material_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("module_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["material_id"], ["materials.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["module_id"], ["material_modules.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )

    # ── ORG QUOTAS ──
    op.create_table(
        "org_quotas",
        sa.Column("org_id", sa.String(255), nullable=False),
        sa.Column("max_documents", sa.Integer(), nullable=True),
        sa.Column("max_storage_bytes", sa.BigInteger(), nullable=True),
        sa.Column("max_generations_per_month", sa.Integer(), nullable=True),
        sa.Column("max_modules_per_generation", sa.Integer(), nullable=True),
        sa.Column("max_tokens_per_month", sa.BigInteger(), nullable=True),
        sa.Column("allowed_models", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("max_users", sa.Integer(), nullable=True),
        sa.Column("max_projects", sa.Integer(), nullable=True),
        sa.Column("current_documents", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column(
            "current_storage_bytes", sa.BigInteger(), server_default=sa.text("0"), nullable=True
        ),
        sa.Column(
            "current_generations_this_month",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=True,
        ),
        sa.Column(
            "current_tokens_this_month", sa.BigInteger(), server_default=sa.text("0"), nullable=True
        ),
        sa.Column("current_users", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column("month_reset_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("plan_name", sa.String(50), server_default=sa.text("'unlimited'"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.PrimaryKeyConstraint("org_id"),
    )

    # ── AUDIT LOGS ──
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("org_id", sa.String(255), nullable=True),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("resource_type", sa.String(50), nullable=True),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.String(500), nullable=True),
        sa.Column("details", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_audit_user", "audit_logs", ["user_id", "created_at"])
    op.create_index("idx_audit_org", "audit_logs", ["org_id", "created_at"])
    op.create_index("idx_audit_action", "audit_logs", ["action", "created_at"])

    # ── FULL-TEXT SEARCH TRIGGERS ──
    # Document search: updates on filename/original_filename changes
    op.execute("""
        CREATE OR REPLACE FUNCTION documents_search_trigger() RETURNS trigger AS $$
        DECLARE
            lang regconfig;
        BEGIN
            lang := COALESCE(NEW.search_language, 'simple')::regconfig;
            NEW.search_vector :=
                to_tsvector(lang, COALESCE(NEW.filename, '') || ' ' || COALESCE(NEW.original_filename, ''));
            RETURN NEW;
        END
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trig_documents_search
            BEFORE INSERT OR UPDATE OF filename, original_filename, search_language
            ON documents
            FOR EACH ROW
            EXECUTE FUNCTION documents_search_trigger();
    """)

    # Material search: updates on title/description changes
    op.execute("""
        CREATE OR REPLACE FUNCTION materials_search_trigger() RETURNS trigger AS $$
        DECLARE
            lang regconfig;
        BEGIN
            lang := COALESCE(NEW.search_language, 'simple')::regconfig;
            NEW.search_vector :=
                to_tsvector(lang, COALESCE(NEW.title, '') || ' ' || COALESCE(NEW.description, ''));
            RETURN NEW;
        END
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trig_materials_search
            BEFORE INSERT OR UPDATE OF title, description, search_language
            ON materials
            FOR EACH ROW
            EXECUTE FUNCTION materials_search_trigger();
    """)

    # Module search: uses parent material's search_language
    op.execute("""
        CREATE OR REPLACE FUNCTION modules_search_trigger() RETURNS trigger AS $$
        DECLARE
            lang regconfig;
        BEGIN
            SELECT COALESCE(m.search_language, 'simple')::regconfig
            INTO lang
            FROM materials m
            WHERE m.id = NEW.material_id;

            NEW.search_vector :=
                to_tsvector(COALESCE(lang, 'simple'::regconfig),
                            COALESCE(NEW.title, '') || ' ' || COALESCE(NEW.content_md, ''));
            RETURN NEW;
        END
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trig_modules_search
            BEFORE INSERT OR UPDATE OF title, content_md
            ON material_modules
            FOR EACH ROW
            EXECUTE FUNCTION modules_search_trigger();
    """)

    # ── updated_at auto-update trigger ──
    op.execute("""
        CREATE OR REPLACE FUNCTION update_updated_at_column() RETURNS trigger AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END
        $$ LANGUAGE plpgsql;
    """)

    for table in (
        "users",
        "projects",
        "materials",
        "material_modules",
        "org_quotas",
        "user_preferences",
    ):
        op.execute(f"""
            CREATE TRIGGER trig_{table}_updated_at
                BEFORE UPDATE ON {table}
                FOR EACH ROW
                EXECUTE FUNCTION update_updated_at_column();
        """)


def downgrade() -> None:
    # Drop triggers first
    for table in (
        "users",
        "projects",
        "materials",
        "material_modules",
        "org_quotas",
        "user_preferences",
    ):
        op.execute(f"DROP TRIGGER IF EXISTS trig_{table}_updated_at ON {table};")

    op.execute("DROP TRIGGER IF EXISTS trig_modules_search ON material_modules;")
    op.execute("DROP TRIGGER IF EXISTS trig_materials_search ON materials;")
    op.execute("DROP TRIGGER IF EXISTS trig_documents_search ON documents;")

    op.execute("DROP FUNCTION IF EXISTS update_updated_at_column();")
    op.execute("DROP FUNCTION IF EXISTS modules_search_trigger();")
    op.execute("DROP FUNCTION IF EXISTS materials_search_trigger();")
    op.execute("DROP FUNCTION IF EXISTS documents_search_trigger();")

    # Drop tables in reverse dependency order
    op.drop_table("audit_logs")
    op.drop_table("org_quotas")
    op.drop_table("ai_images")
    op.drop_table("jobs")
    op.drop_table("exports")
    op.drop_table("module_versions")
    op.drop_table("material_modules")
    op.drop_table("chat_messages")
    op.drop_table("chat_sessions")
    op.drop_table("materials")
    op.drop_table("project_documents")
    op.drop_table("projects")
    op.drop_table("documents")
    op.drop_table("user_preferences")
    op.drop_table("users")
