from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import Field

from backend.models.common import MongoBaseModel, PyObjectId


class SourceStatus(str, Enum):
    DRAFT = "draft"
    APPROVED = "approved"
    RETIRED = "retired"


class IndexingStatus(str, Enum):
    NOT_INDEXED = "not_indexed"
    QUEUED = "queued"
    INDEXING = "indexing"
    INDEXED = "indexed"
    FAILED = "failed"


class HotelInformationFile(MongoBaseModel):
    """
    Metadata about the uploaded file.

    The file itself lives in file storage — not in MongoDB.
    `file_path` and `storage_version` are storage-implementation fields written
    by the upload route so the platform can resolve the file on disk.
    """

    file_name: str = Field(..., description="Original file name as uploaded")
    file_type: str = Field(..., description="pdf | docx | txt | csv | md")
    size_bytes: int = Field(..., ge=0, description="File size in bytes (10 MB limit)")
    sha256: str = Field(..., description="SHA-256 hex digest — detects duplicate uploads")
    uploaded_at: datetime = Field(..., description="When the file was received")
    # Storage-implementation fields (not in the spec schema but persisted by the upload route)
    file_path: Optional[str] = Field(
        default=None,
        description="Relative path inside the upload directory (storage_version 2)",
    )
    storage_version: Optional[int] = Field(
        default=None,
        description="2 = path relative to HOTEL_INFORMATION_UPLOAD_DIR; absent = legacy path",
    )


class HotelInformationIndexing(MongoBaseModel):
    """State of the background indexing job for one source version."""

    status: IndexingStatus = Field(default=IndexingStatus.NOT_INDEXED)
    chunk_count: Optional[int] = Field(default=None, ge=0, description="Chunks now in the vector index")
    embedding_model: Optional[str] = Field(
        default=None,
        description="Embedding model used — a new model means re-index",
    )
    indexed_at: Optional[datetime] = Field(default=None)
    error: Optional[str] = Field(
        default=None,
        description="Short failure reason — never contains source text",
    )


class HotelInformation(MongoBaseModel):
    """
    One document per version of one uploaded hotel information file in one language.

    `created_by` and `approved_by` are plain email strings copied from the PMS
    token at the time of the action. There is no foreign-key reference to a local
    user store because authentication is fully delegated to the HotelMate PMS.
    """

    id: Optional[PyObjectId] = Field(default=None, alias="_id")
    hotel_id: int = Field(...)
    name: str = Field(..., description="Name the Owner sees, e.g. 'Pool and spa rules'")
    language: str = Field(..., description="BCP-47 language tag, e.g. 'en'")
    version_no: int = Field(default=1, ge=1, description="Starts at 1; a change to an approved source creates the next number")
    status: SourceStatus = Field(default=SourceStatus.DRAFT)
    is_internal: bool = Field(
        default=False,
        description="Internal items are never indexed — invisible to guests",
    )
    review_date: Optional[datetime] = Field(
        default=None,
        description="When the hotel should next review this source",
    )
    file: HotelInformationFile
    indexing: HotelInformationIndexing = Field(default_factory=HotelInformationIndexing)
    created_by: Optional[str] = Field(
        default=None,
        description="Email of the PMS user who uploaded — plain string, no FK",
    )
    approved_by: Optional[str] = Field(
        default=None,
        description="Email of the PMS user who approved — plain string, no FK",
    )
    approved_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HotelInformationResponse(MongoBaseModel):
    """Read-only projection returned by the API."""

    id: Optional[PyObjectId] = Field(default=None, alias="_id")
    hotel_id: int
    name: str
    language: str
    version_no: int
    status: SourceStatus
    is_internal: bool
    review_date: Optional[datetime] = None
    file: HotelInformationFile
    indexing: HotelInformationIndexing
    created_by: Optional[str] = None
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
