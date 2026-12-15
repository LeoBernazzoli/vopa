"""SQLite-based CKB storage backend."""

import gzip
import json
import logging
import sqlite3

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.storage.metadata import CKBMetadata, generate_ckb_id
from vopa.v14.storage.protocol import CKBStoreProtocol

logger = logging.getLogger(__name__)

# Compress CKB data if JSON string exceeds this size (1 MB)
COMPRESS_THRESHOLD = 1_000_000


class SQLiteCKBStore(CKBStoreProtocol):
    """SQLite-backed CKB persistence.

    Stores CKB as a JSON blob (optionally gzipped) alongside structured metadata
    for fast listing/querying without full deserialization.

    Args:
        db_path: Path to SQLite database file, or ":memory:" for in-memory.
    """

    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self) -> None:
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS ckb_metadata (
                ckb_id TEXT PRIMARY KEY,
                name TEXT UNIQUE,
                created_at TEXT NOT NULL,
                pipeline_version TEXT NOT NULL,
                parser_used TEXT NOT NULL,
                extraction_model TEXT NOT NULL,
                source_filename TEXT NOT NULL,
                source_file_hash TEXT NOT NULL,
                page_range TEXT,
                n_entities INTEGER NOT NULL,
                n_relations INTEGER NOT NULL,
                n_chunks INTEGER NOT NULL,
                n_entity_types INTEGER NOT NULL,
                avg_chunk_size REAL NOT NULL,
                ingestion_time_seconds REAL NOT NULL,
                entity_types_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ckb_data (
                ckb_id TEXT PRIMARY KEY REFERENCES ckb_metadata(ckb_id) ON DELETE CASCADE,
                data_json TEXT NOT NULL,
                is_compressed INTEGER DEFAULT 0,
                data_version INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS ckb_entity_types (
                ckb_id TEXT REFERENCES ckb_metadata(ckb_id) ON DELETE CASCADE,
                type_name TEXT NOT NULL,
                bloom_default TEXT,
                base_type TEXT,
                description TEXT,
                PRIMARY KEY (ckb_id, type_name)
            );
        """)
        self._conn.commit()

    def save(self, ckb: CompanyKnowledgeBase, metadata: CKBMetadata) -> str:
        if not metadata.ckb_id:
            metadata.ckb_id = generate_ckb_id()

        ckb_id = metadata.ckb_id

        # Serialize CKB
        ckb_data = json.dumps(ckb.serialize(), ensure_ascii=False)
        is_compressed = 0
        if len(ckb_data) > COMPRESS_THRESHOLD:
            ckb_data = gzip.compress(ckb_data.encode("utf-8")).hex()
            is_compressed = 1

        entity_types_json = json.dumps(metadata.entity_types, ensure_ascii=False)

        self._conn.execute(
            """INSERT OR REPLACE INTO ckb_metadata
               (ckb_id, name, created_at, pipeline_version, parser_used,
                extraction_model, source_filename, source_file_hash, page_range,
                n_entities, n_relations, n_chunks, n_entity_types,
                avg_chunk_size, ingestion_time_seconds, entity_types_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                ckb_id,
                metadata.name,
                metadata.created_at.isoformat(),
                metadata.pipeline_version,
                metadata.parser_used,
                metadata.extraction_model,
                metadata.source_filename,
                metadata.source_file_hash,
                metadata.page_range,
                metadata.n_entities,
                metadata.n_relations,
                metadata.n_chunks,
                metadata.n_entity_types,
                metadata.avg_chunk_size,
                metadata.ingestion_time_seconds,
                entity_types_json,
            ),
        )

        self._conn.execute(
            """INSERT OR REPLACE INTO ckb_data
               (ckb_id, data_json, is_compressed, data_version)
               VALUES (?, ?, ?, 1)""",
            (ckb_id, ckb_data, is_compressed),
        )

        # Store entity type definitions for queryability
        self._conn.execute("DELETE FROM ckb_entity_types WHERE ckb_id = ?", (ckb_id,))
        for etd in ckb.entity_type_definitions:
            self._conn.execute(
                """INSERT INTO ckb_entity_types
                   (ckb_id, type_name, bloom_default, base_type, description)
                   VALUES (?, ?, ?, ?, ?)""",
                (ckb_id, etd.name, etd.bloom_default, etd.base_type, etd.description),
            )

        self._conn.commit()
        logger.info(
            f"Saved CKB {ckb_id} ({metadata.n_entities} entities, {metadata.n_relations} relations)"
        )
        return ckb_id

    def load(self, ckb_id: str) -> tuple[CompanyKnowledgeBase, CKBMetadata]:
        # Try direct ID lookup first, then name lookup
        resolved_id = self._resolve_id(ckb_id)
        if resolved_id is None:
            raise KeyError(f"CKB not found: {ckb_id}")

        # Load metadata
        row = self._conn.execute(
            "SELECT * FROM ckb_metadata WHERE ckb_id = ?", (resolved_id,)
        ).fetchone()
        metadata = self._row_to_metadata(row)

        # Load data
        data_row = self._conn.execute(
            "SELECT data_json, is_compressed FROM ckb_data WHERE ckb_id = ?",
            (resolved_id,),
        ).fetchone()
        if data_row is None:
            raise KeyError(f"CKB data not found: {resolved_id}")

        data_json = data_row["data_json"]
        if data_row["is_compressed"]:
            data_json = gzip.decompress(bytes.fromhex(data_json)).decode("utf-8")

        ckb_dict = json.loads(data_json)
        ckb = CompanyKnowledgeBase.deserialize(ckb_dict)

        logger.info(f"Loaded CKB {resolved_id}")
        return ckb, metadata

    def list(self) -> list[CKBMetadata]:
        rows = self._conn.execute("SELECT * FROM ckb_metadata ORDER BY created_at DESC").fetchall()
        return [self._row_to_metadata(row) for row in rows]

    def delete(self, ckb_id: str) -> bool:
        resolved_id = self._resolve_id(ckb_id)
        if resolved_id is None:
            return False
        # CASCADE handles ckb_data and ckb_entity_types
        self._conn.execute("DELETE FROM ckb_metadata WHERE ckb_id = ?", (resolved_id,))
        self._conn.commit()
        logger.info(f"Deleted CKB {resolved_id}")
        return True

    def exists(self, ckb_id: str) -> bool:
        return self._resolve_id(ckb_id) is not None

    def _resolve_id(self, ckb_id: str) -> str | None:
        """Resolve a ckb_id or name to the actual ckb_id."""
        # Direct ID lookup
        row = self._conn.execute(
            "SELECT ckb_id FROM ckb_metadata WHERE ckb_id = ?", (ckb_id,)
        ).fetchone()
        if row:
            return row["ckb_id"]
        # Name lookup
        row = self._conn.execute(
            "SELECT ckb_id FROM ckb_metadata WHERE name = ?", (ckb_id,)
        ).fetchone()
        if row:
            return row["ckb_id"]
        return None

    def _row_to_metadata(self, row: sqlite3.Row) -> CKBMetadata:
        from datetime import datetime

        return CKBMetadata(
            ckb_id=row["ckb_id"],
            name=row["name"],
            created_at=datetime.fromisoformat(row["created_at"]),
            pipeline_version=row["pipeline_version"],
            parser_used=row["parser_used"],
            extraction_model=row["extraction_model"],
            source_filename=row["source_filename"],
            source_file_hash=row["source_file_hash"],
            page_range=row["page_range"],
            n_entities=row["n_entities"],
            n_relations=row["n_relations"],
            n_chunks=row["n_chunks"],
            n_entity_types=row["n_entity_types"],
            avg_chunk_size=row["avg_chunk_size"],
            ingestion_time_seconds=row["ingestion_time_seconds"],
            entity_types=json.loads(row["entity_types_json"]),
        )

    def close(self) -> None:
        self._conn.close()
