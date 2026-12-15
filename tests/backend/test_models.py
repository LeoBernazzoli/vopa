"""Tests for all 15 SQLAlchemy models — instantiation, enums, defaults."""

import uuid
from datetime import datetime

from backend.models import (
    AIImage,
    AuditLog,
    ChatMessage,
    ChatSession,
    Document,
    Export,
    Job,
    Material,
    MaterialModule,
    ModuleVersion,
    OrgQuota,
    Project,
    ProjectDocument,
    User,
    UserPreferences,
)
from backend.models.enums import (
    ConfigStatus,
    DocumentStatus,
    ExportFormat,
    ExportStatus,
    ImageStyle,
    MaterialStatus,
    MaterialType,
    MessageRole,
    MessageType,
    SessionType,
    UserRole,
    VersionSource,
)

# ---------------------------------------------------------------------------
# Enum values
# ---------------------------------------------------------------------------


class TestEnums:
    def test_document_status_values(self):
        assert set(DocumentStatus) == {
            DocumentStatus.UPLOADED,
            DocumentStatus.PROCESSING,
            DocumentStatus.READY,
            DocumentStatus.ERROR,
        }

    def test_material_status_values(self):
        assert MaterialStatus.PENDING.value == "pending"
        assert MaterialStatus.READY.value == "ready"
        assert MaterialStatus.GENERATING.value == "generating"
        assert len(MaterialStatus) == 7

    def test_material_type_values(self):
        assert set(t.value for t in MaterialType) == {
            "course",
            "quiz",
            "slides",
            "flashcards",
            "checklist",
            "map",
        }

    def test_session_type_values(self):
        assert SessionType.GENERAL.value == "general"
        assert SessionType.CONFIGURATION.value == "configuration"

    def test_version_source_values(self):
        assert set(v.value for v in VersionSource) == {
            "ai",
            "user",
            "ai_regenerate",
            "restore",
        }

    def test_user_role_values(self):
        assert UserRole.USER.value == "user"
        assert UserRole.ADMIN.value == "admin"
        assert UserRole.ORG_ADMIN.value == "org_admin"

    def test_export_format_values(self):
        assert ExportFormat.SCORM12.value == "scorm12"
        assert ExportFormat.PDF.value == "pdf"
        assert ExportFormat.HTML5.value == "html5"
        assert len(ExportFormat) == 9

    def test_export_status_values(self):
        assert set(s.value for s in ExportStatus) == {
            "pending",
            "processing",
            "ready",
            "error",
        }

    def test_image_style_values(self):
        assert ImageStyle.EDUCATIONAL.value == "educational"
        assert len(ImageStyle) == 4

    def test_config_status_values(self):
        assert set(s.value for s in ConfigStatus) == {
            "collecting",
            "ready",
            "approved",
            "generating",
        }

    def test_message_role_values(self):
        assert set(r.value for r in MessageRole) == {"user", "assistant", "system"}

    def test_message_type_values(self):
        assert MessageType.TEXT.value == "text"
        assert MessageType.CONFIG_PROPOSAL.value == "config_proposal"


# ---------------------------------------------------------------------------
# Model instantiation and defaults
# ---------------------------------------------------------------------------


class TestUserModel:
    async def test_create_user(self, db):
        user = User(
            zitadel_user_id="zit-42",
            email="alice@example.com",
            name="Alice",
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

        assert isinstance(user.id, uuid.UUID)
        assert user.email == "alice@example.com"
        assert user.role == "user"
        assert user.is_active is True
        assert isinstance(user.created_at, datetime)
        assert isinstance(user.updated_at, datetime)

    async def test_user_preferences(self, db, test_user):
        prefs = UserPreferences(user_id=test_user.id)
        db.add(prefs)
        await db.commit()
        await db.refresh(prefs)

        assert prefs.user_id == test_user.id
        assert prefs.language == "it"
        assert prefs.ui_theme == "light"
        assert prefs.notifications_enabled is True


class TestDocumentModel:
    async def test_create_document(self, db, test_user):
        doc = Document(
            user_id=test_user.id,
            filename="report.pdf",
            original_filename="report.pdf",
            mime_type="application/pdf",
            size_bytes=10240,
            minio_path="path/to/file",
        )
        db.add(doc)
        await db.commit()
        await db.refresh(doc)

        assert isinstance(doc.id, uuid.UUID)
        assert doc.status == "uploaded"
        assert doc.entity_count == 0
        assert doc.relation_count == 0
        assert doc.chunk_count == 0
        assert doc.image_count == 0


class TestProjectModel:
    async def test_create_project(self, db, test_user):
        project = Project(
            user_id=test_user.id,
            title="My Project",
        )
        db.add(project)
        await db.commit()
        await db.refresh(project)

        assert isinstance(project.id, uuid.UUID)
        assert project.document_count == 0
        assert project.material_count == 0
        assert isinstance(project.created_at, datetime)
        assert isinstance(project.updated_at, datetime)

    async def test_project_document_association(self, db, test_user, test_project, test_document):
        pd = ProjectDocument(
            project_id=test_project.id,
            document_id=test_document.id,
        )
        db.add(pd)
        await db.commit()
        await db.refresh(pd)
        assert pd.project_id == test_project.id
        assert pd.document_id == test_document.id


class TestMaterialModel:
    async def test_create_material(self, db, test_user, test_project):
        mat = Material(
            project_id=test_project.id,
            user_id=test_user.id,
            material_type="course",
            config={"key": "value"},
        )
        db.add(mat)
        await db.commit()
        await db.refresh(mat)

        assert isinstance(mat.id, uuid.UUID)
        assert mat.status == "pending"
        assert mat.module_count == 0
        assert mat.config == {"key": "value"}

    async def test_material_module(self, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            content_md="# Hello",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        assert isinstance(module.id, uuid.UUID)
        assert module.is_manually_edited is False
        assert module.content_md == "# Hello"

    async def test_module_version(self, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        version = ModuleVersion(
            module_id=module.id,
            version_number=1,
            source="ai",
            content_md="First version",
        )
        db.add(version)
        await db.commit()
        await db.refresh(version)

        assert isinstance(version.id, uuid.UUID)
        assert version.version_number == 1
        assert version.source == "ai"


class TestChatModels:
    async def test_chat_session(self, db, test_user, test_project):
        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
            session_type="general",
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

        assert isinstance(session.id, uuid.UUID)
        assert session.message_count == 0
        assert session.session_type == "general"

    async def test_chat_message(self, db, test_user, test_project):
        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

        msg = ChatMessage(
            session_id=session.id,
            role="user",
            content="Hello AI",
        )
        db.add(msg)
        await db.commit()
        await db.refresh(msg)

        assert isinstance(msg.id, uuid.UUID)
        assert msg.role == "user"
        assert msg.message_type == "text"


class TestJobModel:
    async def test_create_job(self, db, test_user):
        job = Job(
            user_id=test_user.id,
            job_type="gdpr_export",
        )
        db.add(job)
        await db.commit()
        await db.refresh(job)

        assert isinstance(job.id, uuid.UUID)
        assert job.status == "queued"
        assert job.progress == 0.0


class TestExportModel:
    async def test_create_export(self, db, test_user, test_material):
        export = Export(
            material_id=test_material.id,
            user_id=test_user.id,
            format="pdf",
        )
        db.add(export)
        await db.commit()
        await db.refresh(export)

        assert isinstance(export.id, uuid.UUID)
        assert export.status == "pending"
        assert export.download_count == 0


class TestAIImageModel:
    async def test_create_ai_image(self, db, test_user):
        img = AIImage(
            user_id=test_user.id,
            prompt="A diagram of neural networks",
            minio_path="path/to/image.png",
            style="diagram",
        )
        db.add(img)
        await db.commit()
        await db.refresh(img)

        assert isinstance(img.id, uuid.UUID)
        assert img.prompt == "A diagram of neural networks"


class TestOrgQuotaModel:
    async def test_create_quota(self, db):
        quota = OrgQuota(
            org_id="org-quota-test",
            max_documents=100,
            max_storage_bytes=10_737_418_240,
            plan_name="pro",
        )
        db.add(quota)
        await db.commit()
        await db.refresh(quota)

        assert quota.org_id == "org-quota-test"
        assert quota.max_documents == 100
        assert quota.current_documents == 0
        assert quota.plan_name == "pro"

    async def test_null_limits_mean_unlimited(self, db):
        quota = OrgQuota(org_id="org-unlimited")
        db.add(quota)
        await db.commit()
        await db.refresh(quota)

        assert quota.max_documents is None
        assert quota.max_generations_per_month is None


class TestAuditLogModel:
    async def test_create_audit_log(self, db, test_user):
        log = AuditLog(
            user_id=test_user.id,
            action="document.upload",
            resource_type="document",
            resource_id=uuid.uuid4(),
            details={"filename": "test.pdf"},
        )
        db.add(log)
        await db.commit()
        await db.refresh(log)

        assert isinstance(log.id, int)
        assert log.action == "document.upload"
        assert log.details["filename"] == "test.pdf"
