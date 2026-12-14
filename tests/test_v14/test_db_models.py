"""Tests for V14 database models (table definitions and column verification)."""

import pytest

from vopa.v14.db.tables import (
    V14BlueprintModel,
    V14ChunkModel,
    V14CourseConfigModel,
    V14DocumentModel,
    V14EntityModel,
    V14EntitySourceModel,
    V14HierarchyNodeModel,
    V14LearnerProgressModel,
    V14RelationModel,
    V14RuntimePackageModel,
)


class TestTableNames:
    """Verify all V14 tables use correct prefix."""

    @pytest.mark.parametrize(
        "model,expected_name",
        [
            (V14DocumentModel, "v14_documents"),
            (V14EntityModel, "v14_entities"),
            (V14EntitySourceModel, "v14_entity_sources"),
            (V14RelationModel, "v14_relations"),
            (V14ChunkModel, "v14_chunks"),
            (V14HierarchyNodeModel, "v14_hierarchy_nodes"),
            (V14CourseConfigModel, "v14_course_configs"),
            (V14BlueprintModel, "v14_blueprints"),
            (V14RuntimePackageModel, "v14_runtime_packages"),
            (V14LearnerProgressModel, "v14_learner_progress"),
        ],
    )
    def test_table_name(self, model, expected_name):
        assert model.__tablename__ == expected_name


class TestColumnPresence:
    """Verify required columns exist in each table."""

    def _column_names(self, model):
        return {c.name for c in model.__table__.columns}

    def test_document_columns(self):
        cols = self._column_names(V14DocumentModel)
        assert {
            "id",
            "source_path",
            "title",
            "doc_format",
            "content_hash",
            "status",
            "created_at",
        } <= cols

    def test_entity_columns(self):
        cols = self._column_names(V14EntityModel)
        assert {"id", "canonical_name", "entity_type", "definition", "aliases"} <= cols

    def test_entity_source_columns(self):
        cols = self._column_names(V14EntitySourceModel)
        assert {"id", "entity_id", "document_id", "confidence"} <= cols

    def test_relation_columns(self):
        cols = self._column_names(V14RelationModel)
        assert {"id", "source_entity_id", "target_entity_id", "relation_type", "strength"} <= cols

    def test_chunk_columns(self):
        cols = self._column_names(V14ChunkModel)
        assert {"id", "document_id", "content", "entity_ids"} <= cols

    def test_hierarchy_node_columns(self):
        cols = self._column_names(V14HierarchyNodeModel)
        assert {"id", "entity_id", "parent_entity_id", "hierarchy_type", "depth"} <= cols

    def test_course_config_columns(self):
        cols = self._column_names(V14CourseConfigModel)
        assert {"id", "title", "language", "config_json", "created_at"} <= cols

    def test_blueprint_columns(self):
        cols = self._column_names(V14BlueprintModel)
        assert {"id", "course_config_id", "status", "modules_json", "course_arc_json"} <= cols

    def test_runtime_package_columns(self):
        cols = self._column_names(V14RuntimePackageModel)
        assert {
            "id",
            "course_config_id",
            "blueprint_id",
            "agent_system_prompt",
            "modules_json",
        } <= cols

    def test_learner_progress_columns(self):
        cols = self._column_names(V14LearnerProgressModel)
        assert {"id", "learner_id", "runtime_package_id", "status", "current_module_index"} <= cols


class TestForeignKeys:
    """Verify foreign key relationships are correctly defined."""

    def _fk_target_tables(self, model):
        """Get set of target table names for all FKs."""
        tables = set()
        for c in model.__table__.columns:
            for fk in c.foreign_keys:
                tables.add(fk.column.table.name)
        return tables

    def test_entity_references_document(self):
        tables = self._fk_target_tables(V14EntityModel)
        assert "v14_documents" in tables

    def test_entity_source_references(self):
        tables = self._fk_target_tables(V14EntitySourceModel)
        assert "v14_entities" in tables
        assert "v14_documents" in tables

    def test_relation_references_entities(self):
        tables = self._fk_target_tables(V14RelationModel)
        assert "v14_entities" in tables

    def test_chunk_references_document(self):
        tables = self._fk_target_tables(V14ChunkModel)
        assert "v14_documents" in tables

    def test_blueprint_references_config(self):
        tables = self._fk_target_tables(V14BlueprintModel)
        assert "v14_course_configs" in tables

    def test_runtime_package_references(self):
        tables = self._fk_target_tables(V14RuntimePackageModel)
        assert "v14_course_configs" in tables
        assert "v14_blueprints" in tables

    def test_learner_progress_references(self):
        tables = self._fk_target_tables(V14LearnerProgressModel)
        assert "v14_runtime_packages" in tables
