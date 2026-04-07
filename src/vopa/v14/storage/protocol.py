"""Abstract interface for CKB persistence."""

from abc import ABC, abstractmethod

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.storage.metadata import CKBMetadata


class CKBStoreProtocol(ABC):
    """Interface for CKB storage backends (SQLite, PostgreSQL, etc.)."""

    @abstractmethod
    def save(self, ckb: CompanyKnowledgeBase, metadata: CKBMetadata) -> str:
        """Save CKB and metadata. Returns ckb_id."""
        ...

    @abstractmethod
    def load(self, ckb_id: str) -> tuple[CompanyKnowledgeBase, CKBMetadata]:
        """Load CKB by id or name. Returns (ckb, metadata). Raises KeyError if not found."""
        ...

    @abstractmethod
    def list(self) -> list[CKBMetadata]:
        """List all saved CKBs (metadata only, no deserialization)."""
        ...

    @abstractmethod
    def delete(self, ckb_id: str) -> bool:
        """Delete CKB. Returns True if it existed, False otherwise."""
        ...

    @abstractmethod
    def exists(self, ckb_id: str) -> bool:
        """Check if a CKB exists by id or name."""
        ...
