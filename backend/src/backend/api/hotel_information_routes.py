import asyncio
import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from bson import ObjectId
from fastapi import APIRouter, File, Form, Header, HTTPException, Path as ApiPath, UploadFile
from pydantic import BaseModel

from backend.api.control_panel_hotel_routes import fetch_logged_user_hotels
from backend.config import BASE_DIR, HOTEL_INFORMATION_UPLOAD_DIR
from backend.db.database import db_manager

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/control-panel/hotels", tags=["Control Panel Hotel Information"])

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".csv", ".md", ".markdown"}
SourceStatus = Literal["draft", "approved"]


class HotelInformationSource(BaseModel):
    id: str
    name: str
    language: str
    fileName: str
    fileType: str
    sizeBytes: int
    uploadedAt: datetime
    status: SourceStatus


class SourceStatusUpdate(BaseModel):
    status: SourceStatus


def _get_collection():
    if db_manager.db is None:
        raise HTTPException(status_code=503, detail="Database connection is not available.")
    return db_manager.db["hotel_information"]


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
    return HotelInformationSource(
        id=str(document["_id"]),
        name=document["name"],
        language=document["language"],
        fileName=file_metadata["file_name"],
        fileType=file_metadata["file_type"],
        sizeBytes=file_metadata["size_bytes"],
        uploadedAt=file_metadata["uploaded_at"],
        status=document["status"],
    )


@router.get("/{hotel_id}/sources", response_model=list[HotelInformationSource])
async def list_hotel_information_sources(
    hotel_id: int = ApiPath(gt=0),
    authorization: str | None = Header(default=None),
) -> list[HotelInformationSource]:
    await _require_hotel_access(hotel_id, authorization)
    cursor = _get_collection().find({"hotel_id": hotel_id}).sort("created_at", -1)
    documents = await cursor.to_list(length=1000)
    return [_serialize_source(document) for document in documents]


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
    result = await collection.update_one(
        {"_id": ObjectId(source_id), "hotel_id": hotel_id},
        {"$set": {"status": payload.status, "updated_at": datetime.now(timezone.utc)}},
    )
    if not result.matched_count:
        raise HTTPException(status_code=404, detail="Hotel information source not found.")

    document = await collection.find_one({"_id": ObjectId(source_id), "hotel_id": hotel_id})
    if document is None:
        raise HTTPException(status_code=404, detail="Hotel information source not found.")
    return _serialize_source(document)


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

    stored_path = (document.get("file") or {}).get("file_path")
    if not isinstance(stored_path, str) or not stored_path:
        raise HTTPException(status_code=500, detail="Stored source file metadata is invalid.")
    file_path = (BASE_DIR / stored_path).resolve()
    storage_root = HOTEL_INFORMATION_UPLOAD_DIR.resolve()
    try:
        file_path.relative_to(storage_root)
    except ValueError as exc:
        raise HTTPException(status_code=500, detail="Stored source file path is invalid.") from exc

    try:
        await asyncio.to_thread(file_path.unlink, missing_ok=True)
    except OSError as exc:
        logger.exception("Could not remove hotel information source file %s", file_path)
        raise HTTPException(status_code=500, detail="Could not delete the source file.") from exc

    result = await collection.delete_one(query)
    if not result.deleted_count:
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
    relative_file_path = file_path.relative_to(BASE_DIR).as_posix()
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
            "uploaded_at": uploaded_at,
        },
        "created_at": uploaded_at,
        "updated_at": uploaded_at,
    }

    try:
        await asyncio.to_thread(hotel_directory.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(file_path.write_bytes, content)
        await collection.insert_one(document)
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
