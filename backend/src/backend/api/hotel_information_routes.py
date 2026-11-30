import asyncio
import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from bson import ObjectId
from fastapi import APIRouter, File, Form, Header, HTTPException, Path as ApiPath, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.config import (
    BASE_DIR,
    HOTEL_INFORMATION_UPLOAD_DIR,
    OLLAMA_EMBEDDING_MODEL,
)
from backend.database.database import db_manager
from backend.models.documents import HotelInformationDocument, document_dict
from beanie.odm.queries.update import UpdateResponse
from backend.rag.indexer import delete_source_vectors, index_source
from backend.service.pms_hotel_service import fetch_logged_user_hotels

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/control-panel/hotels", tags=["Control Panel Hotel Information"])

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".csv", ".md", ".markdown"}
SourceStatus = Literal["draft", "approved"]
IndexingStatus = Literal["not_indexed", "indexing", "indexed", "failed"]


class HotelInformationSource(BaseModel):
    id: str
    name: str
    language: str
    fileName: str
    fileType: str
    sizeBytes: int
    uploadedAt: datetime
    status: SourceStatus
    indexingStatus: IndexingStatus = "not_indexed"


class SourceStatusUpdate(BaseModel):
    status: SourceStatus

def _get_collection():
    if db_manager.db is None:
        raise HTTPException(status_code=503, detail="Database connection is not available.")
    return HotelInformationDocument


async def _require_hotel_access(hotel_id: int, authorization: str | None) -> None:
    hotels = await fetch_logged_user_hotels(authorization)
    if not any(hotel.get("hotelID") == hotel_id for hotel in hotels):
        raise HTTPException(status_code=403, detail="You do not have access to this hotel.")



def _safe_file_name(file_name: str | None) -> str:
    normalized_name = (file_name or "").replace("\\", "/").rsplit("/", maxsplit=1)[-1].strip()
    if not normalized_name or normalized_name in {".", ".."}:
        raise HTTPException(status_code=400, detail="A valid file name is required.")
    return normalized_name


def _serialize_source(document: dict) -> HotelInformationSource:
    file_metadata = document.get("file") or {}
    indexing = document.get("indexing") or {}
    return HotelInformationSource(
        id=str(document["_id"]),
        name=document["name"],
        language=document["language"],
        fileName=file_metadata["file_name"],
        fileType=file_metadata["file_type"],
        sizeBytes=file_metadata["size_bytes"],
        uploadedAt=file_metadata["uploaded_at"],
        status=document["status"],
        indexingStatus=indexing.get("status", "not_indexed"),
    )


def _resolve_source_file(file_metadata: dict) -> Path:
    stored_path = file_metadata.get("file_path")
    if not isinstance(stored_path, str) or not stored_path:
        raise HTTPException(status_code=500, detail="Stored source file metadata is invalid.")

    storage_root = HOTEL_INFORMATION_UPLOAD_DIR.resolve()
    if file_metadata.get("storage_version") == 2:
        file_path = (storage_root / stored_path).resolve()
        try:
            file_path.relative_to(storage_root)
        except ValueError as exc:
            raise HTTPException(status_code=500, detail="Stored source file path is invalid.") from exc
        return file_path

    file_path = (BASE_DIR / stored_path).resolve()
    legacy_root = (BASE_DIR / "data" / "hotel_information_uploads").resolve()
    try:
        legacy_relative_path = file_path.relative_to(legacy_root)
    except ValueError:
        legacy_relative_path = None

    if legacy_relative_path is not None:
        shared_file_path = (storage_root / legacy_relative_path).resolve()
        if shared_file_path.is_file():
            return shared_file_path
        return file_path

    try:
        file_path.relative_to(storage_root)
    except ValueError as exc:
        raise HTTPException(status_code=500, detail="Stored source file path is invalid.") from exc
    return file_path


@router.get("/{hotel_id}/sources", response_model=list[HotelInformationSource])
async def list_hotel_information_sources(
    hotel_id: int = ApiPath(gt=0),
    authorization: str | None = Header(default=None),
) -> list[HotelInformationSource]:
    await _require_hotel_access(hotel_id, authorization)
    documents = await _get_collection().find({"hotel_id": hotel_id}).sort("-created_at").limit(1000).to_list()
    return [_serialize_source(document_dict(document)) for document in documents]


@router.get("/{hotel_id}/sources/{source_id}/download")
async def download_hotel_information_source(
    hotel_id: Annotated[int, ApiPath(gt=0)],
    source_id: str,
    authorization: str | None = Header(default=None),
) -> FileResponse:
    await _require_hotel_access(hotel_id, authorization)
    if not ObjectId.is_valid(source_id):
        raise HTTPException(status_code=404, detail="Hotel information source not found.")

    document = await _get_collection().find_one({"_id": ObjectId(source_id), "hotel_id": hotel_id})
    if document is None:
        raise HTTPException(status_code=404, detail="Hotel information source not found.")

    source = document_dict(document)
    file_metadata = source.get("file") or {}
    file_path = _resolve_source_file(file_metadata)
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="The stored source file is missing.")

    return FileResponse(
        path=file_path,
        filename=file_metadata.get("file_name") or file_path.name,
        media_type="application/octet-stream",
    )


@router.patch("/{hotel_id}/sources/{source_id}", response_model=HotelInformationSource)
async def update_hotel_information_source_status(
    hotel_id: Annotated[int, ApiPath(gt=0)],
    source_id: str,
    payload: SourceStatusUpdate,
    authorization: str | None = Header(default=None),
) -> HotelInformationSource:
    await _require_hotel_access(hotel_id, authorization)
    if not ObjectId.is_valid(source_id):
        raise HTTPException(status_code=404, detail="Hotel information source not found.")

    collection = _get_collection()
    query = {"_id": ObjectId(source_id), "hotel_id": hotel_id}
    if payload.status == "draft":
        query["indexing.status"] = {"$ne": "indexing"}
    document = await collection.find_one(query).update(
        {"$set": {
            "status": payload.status,
            "updated_at": datetime.now(timezone.utc),
            **({"indexing.status": "not_indexed"} if payload.status == "draft" else {}),
        }}, response_type=UpdateResponse.NEW_DOCUMENT)
    if document is None:
        if payload.status == "draft":
            document = await collection.find_one({"_id": ObjectId(source_id), "hotel_id": hotel_id})
            if document is not None and document.indexing.status == "indexing":
                raise HTTPException(status_code=409, detail="This source is currently being indexed.")
        raise HTTPException(status_code=404, detail="Hotel information source not found.")

    document = await collection.find_one({"_id": ObjectId(source_id), "hotel_id": hotel_id})
    if document is None:
        raise HTTPException(status_code=404, detail="Hotel information source not found.")
    if payload.status == "draft":
        try:
            await asyncio.to_thread(delete_source_vectors, hotel_id, source_id)
        except Exception as exc:
            logger.exception("Could not remove vectors for hotel information source %s", source_id)
            raise HTTPException(
                status_code=500,
                detail="Could not remove the source from the knowledge index.",
            ) from exc
    return _serialize_source(document_dict(document))


@router.post("/{hotel_id}/sources/{source_id}/index", response_model=HotelInformationSource)
async def index_hotel_information_source(
    hotel_id: Annotated[int, ApiPath(gt=0)],
    source_id: str,
    authorization: str | None = Header(default=None),
) -> HotelInformationSource:
    await _require_hotel_access(hotel_id, authorization)
    if not ObjectId.is_valid(source_id):
        raise HTTPException(status_code=404, detail="Hotel information source not found.")

    collection = _get_collection()
    query = {"_id": ObjectId(source_id), "hotel_id": hotel_id}
    document = await collection.find_one(query)
    if document is None:
        raise HTTPException(status_code=404, detail="Hotel information source not found.")
    logger.info(
        "Index request for source %s: status=%s indexing.status=%s deleting=%s",
        source_id, document.status, document.indexing.status, getattr(document, "deleting", None),
    )
    if document.indexing.status == "indexing":
        logger.warning("Index 409 for source %s: already marked as indexing (stale flag if no job is running).", source_id)
        raise HTTPException(status_code=409, detail="This source is already being indexed.")
    if document.status != "approved":
        logger.warning("Index 409 for source %s: status is %r, not 'approved'.", source_id, document.status)
        raise HTTPException(status_code=409, detail="Only approved sources can be indexed.")

    document_data = document_dict(document)
    file_path = _resolve_source_file(document_data.get("file") or {})
    if not file_path.is_file():
        logger.warning("Index 409 for source %s: stored file not found at %s.", source_id, file_path)
        await document.update({"$set": {
                "indexing.status": "failed",
                "indexing.error": "The stored source file is missing. Re-upload it before indexing.",
                "updated_at": datetime.now(timezone.utc),
            }})
        raise HTTPException(
            status_code=409,
            detail="The stored source file is missing. Re-upload it before indexing.",
        )

    now = datetime.now(timezone.utc)
    claim = await collection.find_one({**query, "status": "approved", "indexing.status": {"$ne": "indexing"}, "deleting": {"$ne": True}}).update({"$set": {"indexing.status": "indexing", "indexing.error": None, "updated_at": now}}, response_type=UpdateResponse.NEW_DOCUMENT)
    if claim is None:
        logger.warning("Index 409 for source %s: claim failed (deleting flag set or concurrent update).", source_id)
        raise HTTPException(status_code=409, detail="This source is no longer available for indexing.")

    try:
        chunk_count = await asyncio.to_thread(
            index_source,
            file_path,
            hotel_id,
            source_id,
            document.name,
            document.language,
        )
    except FileNotFoundError as exc:
        detail = "The stored source file is missing. Re-upload it before indexing."
        logger.exception("Source file disappeared while indexing hotel information source %s", source_id)
        await document.update({"$set": {
                "indexing.status": "failed",
                "indexing.error": detail,
                "updated_at": datetime.now(timezone.utc),
            }})
        raise HTTPException(status_code=409, detail=detail) from exc
    except Exception as exc:
        logger.exception("Could not index hotel information source %s", source_id)
        await document.update({"$set": {
                "indexing.status": "failed",
                "indexing.error": "Check the source file and local Ollama service, then retry.",
                "updated_at": datetime.now(timezone.utc),
            }})
        raise HTTPException(
            status_code=502,
            detail="Could not index the source. Check the source file and local Ollama service, then retry.",
        ) from exc

    await document.update({"$set": {
            "indexing.status": "indexed",
            "indexing.chunk_count": chunk_count,
            "indexing.model": OLLAMA_EMBEDDING_MODEL,
            "indexing.indexed_at": datetime.now(timezone.utc),
            "indexing.error": None,
            "updated_at": datetime.now(timezone.utc),
        }})
    indexed_document = await collection.find_one(query)
    if indexed_document is None:
        raise HTTPException(status_code=404, detail="Hotel information source not found.")
    return _serialize_source(document_dict(indexed_document))


@router.put("/{hotel_id}/sources/{source_id}/file", response_model=HotelInformationSource)
async def reupload_hotel_information_source(
    hotel_id: Annotated[int, ApiPath(gt=0)],
    source_id: str,
    file: Annotated[UploadFile, File()],
    authorization: str | None = Header(default=None),
) -> HotelInformationSource:
    """Replace a source's stored file and mark it for reindexing."""
    await _require_hotel_access(hotel_id, authorization)
    if not ObjectId.is_valid(source_id):
        raise HTTPException(status_code=404, detail="Hotel information source not found.")

    collection = _get_collection()
    query = {"_id": ObjectId(source_id), "hotel_id": hotel_id}
    document = await collection.find_one(query)
    if document is None:
        raise HTTPException(status_code=404, detail="Hotel information source not found.")
    if document.indexing.status == "indexing" or getattr(document, "deleting", False):
        raise HTTPException(status_code=409, detail="This source is currently being indexed or deleted.")

    original_name = _safe_file_name(file.filename)
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="Unsupported file type. Upload PDF, DOCX, TXT, CSV, or Markdown files.",
        )

    content = await file.read(MAX_FILE_SIZE_BYTES + 1)
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(status_code=413, detail="Files must be 10 MB or smaller.")
    if not content:
        raise HTTPException(status_code=400, detail="Empty files cannot be uploaded.")

    old_file_path = _resolve_source_file(document_dict(document).get("file") or {})
    uploaded_at = datetime.now(timezone.utc)
    file_type = "md" if extension == ".markdown" else extension.lstrip(".")
    # Keep one stable file per source and format so reuploads replace the file
    # instead of accumulating a new content-addressed file each time.
    stored_name = f"{source_id}{extension}"
    hotel_directory = HOTEL_INFORMATION_UPLOAD_DIR / str(hotel_id)
    new_file_path = hotel_directory / stored_name
    temporary_file_path = new_file_path.with_name(f".{new_file_path.name}.reupload")
    relative_file_path = new_file_path.relative_to(HOTEL_INFORMATION_UPLOAD_DIR.resolve()).as_posix()

    try:
        await asyncio.to_thread(hotel_directory.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(temporary_file_path.write_bytes, content)
        update_query = {
            **query,
            "indexing.status": {"$ne": "indexing"},
            "deleting": {"$ne": True},
        }
        updated_document = await collection.find_one(update_query).update(
            {
                "$set": {
                    "indexing.status": "not_indexed",
                    "indexing.error": None,
                    "file": {
                        "file_name": original_name,
                        "file_type": file_type,
                        "size_bytes": len(content),
                        "sha256": hashlib.sha256(content).hexdigest(),
                        "file_path": relative_file_path,
                        "storage_version": 2,
                        "uploaded_at": uploaded_at,
                    },
                    "updated_at": uploaded_at,
                }
            },
            response_type=UpdateResponse.NEW_DOCUMENT,
        )
        if updated_document is None:
            await asyncio.to_thread(temporary_file_path.unlink, missing_ok=True)
            raise HTTPException(status_code=404, detail="Hotel information source not found.")

        await asyncio.to_thread(temporary_file_path.replace, new_file_path)
        try:
            await asyncio.to_thread(delete_source_vectors, hotel_id, source_id)
        except Exception:
            logger.exception("Could not remove old vectors after reuploading source %s", source_id)
            await updated_document.update({"$set": {"indexing.status": "failed"}})
            raise HTTPException(status_code=500, detail="The file was replaced, but its old index could not be removed.")

        if old_file_path.resolve() != new_file_path.resolve():
            await asyncio.to_thread(old_file_path.unlink, missing_ok=True)
    except HTTPException:
        raise
    except Exception as exc:
        await asyncio.to_thread(temporary_file_path.unlink, missing_ok=True)
        logger.exception("Could not reupload hotel information source %s", source_id)
        raise HTTPException(status_code=500, detail="Could not replace the source file.") from exc

    return _serialize_source(document_dict(updated_document))


@router.delete("/{hotel_id}/sources/{source_id}", status_code=204)
async def delete_hotel_information_source(
    hotel_id: Annotated[int, ApiPath(gt=0)],
    source_id: str,
    authorization: str | None = Header(default=None),
) -> None:
    await _require_hotel_access(hotel_id, authorization)
    if not ObjectId.is_valid(source_id):
        raise HTTPException(status_code=404, detail="Hotel information source not found.")

    collection = _get_collection()
    query = {"_id": ObjectId(source_id), "hotel_id": hotel_id}
    document = await collection.find_one(query)
    if document is None:
        raise HTTPException(status_code=404, detail="Hotel information source not found.")
    if document.indexing.status == "indexing":
        raise HTTPException(status_code=409, detail="This source is currently being indexed.")

    file_path = _resolve_source_file(document_dict(document).get("file") or {})
    # Vector metadata stores the MongoDB _id as a canonical string. Use the
    # persisted ID so cleanup matches the exact source even if the URL casing
    # differs from the stored representation.
    vector_source_id = str(document.id)

    claim = await collection.find_one({**query, "indexing.status": {"$ne": "indexing"}, "deleting": {"$ne": True}}).update({"$set": {"deleting": True, "updated_at": datetime.now(timezone.utc)}}, response_type=UpdateResponse.NEW_DOCUMENT)
    if not claim:
        raise HTTPException(status_code=409, detail="This source is currently being indexed or deleted.")
    try:
        await asyncio.to_thread(delete_source_vectors, hotel_id, vector_source_id)
        await asyncio.to_thread(file_path.unlink, missing_ok=True)
    except Exception as exc:
        await claim.update({"$set": {"deleting": False, "updated_at": datetime.now(timezone.utc)}})
        logger.exception("Could not remove hotel information source data %s", source_id)
        raise HTTPException(status_code=500, detail="Could not delete the source and its indexed data.") from exc

    result = await claim.delete()
    if result is None or not result.deleted_count:
        raise HTTPException(status_code=404, detail="Hotel information source not found.")


@router.post("/{hotel_id}/sources", response_model=HotelInformationSource, status_code=201)
async def upload_hotel_information_source(
    hotel_id: Annotated[int, ApiPath(gt=0)],
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form(min_length=1, max_length=120)],
    language: Annotated[Literal["en", "si", "ta"], Form()],
    authorization: str | None = Header(default=None),
) -> HotelInformationSource:
    await _require_hotel_access(hotel_id, authorization)
    source_name = name.strip()
    if not source_name:
        raise HTTPException(status_code=400, detail="A source name is required.")
    original_name = _safe_file_name(file.filename)
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="Unsupported file type. Upload PDF, DOCX, TXT, CSV, or Markdown files.",
        )

    content = await file.read(MAX_FILE_SIZE_BYTES + 1)
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(status_code=413, detail="Files must be 10 MB or smaller.")
    if not content:
        raise HTTPException(status_code=400, detail="Empty files cannot be uploaded.")

    collection = _get_collection()
    object_id = ObjectId()
    stored_name = f"{object_id}{extension}"
    hotel_directory = HOTEL_INFORMATION_UPLOAD_DIR / str(hotel_id)
    file_path = hotel_directory / stored_name
    relative_file_path = file_path.relative_to(HOTEL_INFORMATION_UPLOAD_DIR.resolve()).as_posix()
    uploaded_at = datetime.now(timezone.utc)
    file_type = extension.lstrip(".")
    if file_type == "markdown":
        file_type = "md"
    document = {
        "_id": object_id,
        "hotel_id": hotel_id,
        "name": source_name,
        "language": language,
        "status": "draft",
        "indexing": {"status": "not_indexed"},
        "file": {
            "file_name": original_name,
            "file_type": file_type,
            "size_bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "file_path": relative_file_path,
            "storage_version": 2,
            "uploaded_at": uploaded_at,
        },
        "created_at": uploaded_at,
        "updated_at": uploaded_at,
    }

    try:
        await asyncio.to_thread(hotel_directory.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(file_path.write_bytes, content)
        model = HotelInformationDocument(**{**document, "_id": object_id})
        await model.insert()
    except Exception as exc:
        try:
            await asyncio.to_thread(file_path.unlink, missing_ok=True)
        except OSError:
            logger.exception("Could not remove incomplete hotel information upload %s", file_path)
        logger.exception("Could not save hotel information source for hotel %s", hotel_id)
        raise HTTPException(
            status_code=500,
            detail="Could not save the hotel information source.",
        ) from exc

    return _serialize_source(document)
