from unittest.mock import AsyncMock, MagicMock

from bson import ObjectId
from fastapi.testclient import TestClient

from backend.api import hotel_information_routes
from backend.main import app

client = TestClient(app)


def configure_sources(monkeypatch, tmp_path, hotels=None):
    collection = MagicMock()
    collection.insert_one = AsyncMock()
    collection.update_one = AsyncMock()
    collection.find_one = AsyncMock()
    collection.delete_one = AsyncMock()
    cursor = MagicMock()
    cursor.sort.return_value = cursor
    cursor.to_list = AsyncMock(return_value=[])
    collection.find.return_value = cursor

    monkeypatch.setattr(
        hotel_information_routes.db_manager,
        "db",
        {"hotel_information": collection},
    )
    monkeypatch.setattr(
        hotel_information_routes,
        "HOTEL_INFORMATION_UPLOAD_DIR",
        tmp_path / "uploads",
    )
    monkeypatch.setattr(hotel_information_routes, "BASE_DIR", tmp_path)
    monkeypatch.setattr(
        hotel_information_routes,
        "fetch_logged_user_hotels",
        AsyncMock(return_value=hotels or [{"hotelID": 12}]),
    )
    return collection, cursor


def test_upload_source_saves_file_and_path_metadata(monkeypatch, tmp_path):
    collection, cursor = configure_sources(monkeypatch, tmp_path)

    response = client.post(
        "/api/control-panel/hotels/12/sources",
        headers={"Authorization": "Bearer token"},
        data={"name": "Pool rules", "language": "en"},
        files={"file": ("pool-rules.md", b"# Pool rules", "text/markdown")},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "Pool rules"
    assert response.json()["language"] == "en"
    assert response.json()["fileName"] == "pool-rules.md"
    assert response.json()["fileType"] == "md"
    assert response.json()["sizeBytes"] == len(b"# Pool rules")
    document = collection.insert_one.await_args.args[0]
    saved_file = tmp_path / "uploads" / document["file"]["file_path"]
    assert saved_file.read_bytes() == b"# Pool rules"
    assert document["file"]["file_path"] == f"12/{response.json()['id']}.md"
    assert document["file"]["storage_version"] == 2
    assert document["file"]["file_name"] == "pool-rules.md"
    assert document["name"] == "Pool rules"
    assert document["language"] == "en"
    assert document["status"] == "draft"

    cursor.to_list.return_value = [document]
    listed = client.get(
        "/api/control-panel/hotels/12/sources",
        headers={"Authorization": "Bearer token"},
    )
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == response.json()["id"]


def test_upload_source_rejects_unsupported_file_type(monkeypatch, tmp_path):
    configure_sources(monkeypatch, tmp_path)

    response = client.post(
        "/api/control-panel/hotels/12/sources",
        headers={"Authorization": "Bearer token"},
        data={"name": "Install notes", "language": "en"},
        files={"file": ("notes.exe", b"nope", "application/octet-stream")},
    )

    assert response.status_code == 415


def test_upload_source_rejects_file_over_size_limit(monkeypatch, tmp_path):
    configure_sources(monkeypatch, tmp_path)
    monkeypatch.setattr(hotel_information_routes, "MAX_FILE_SIZE_BYTES", 4)

    response = client.post(
        "/api/control-panel/hotels/12/sources",
        headers={"Authorization": "Bearer token"},
        data={"name": "Install notes", "language": "en"},
        files={"file": ("notes.txt", b"12345", "text/plain")},
    )

    assert response.status_code == 413


def test_upload_source_rejects_hotel_without_access(monkeypatch, tmp_path):
    configure_sources(monkeypatch, tmp_path, hotels=[{"hotelID": 99}])

    response = client.post(
        "/api/control-panel/hotels/12/sources",
        headers={"Authorization": "Bearer token"},
        data={"name": "Pool rules", "language": "en"},
        files={"file": ("pool-rules.md", b"# Pool rules", "text/markdown")},
    )

    assert response.status_code == 403
    assert not (tmp_path / "uploads").exists()


def test_source_status_can_be_changed_as_metadata(monkeypatch, tmp_path):
    collection, _ = configure_sources(monkeypatch, tmp_path)
    source_id = ObjectId()
    document = {
        "_id": source_id,
        "name": "Pool rules",
        "language": "en",
        "status": "approved",
        "file": {
            "file_name": "pool-rules.md",
            "file_type": "md",
            "size_bytes": 4,
            "uploaded_at": "2026-01-01T00:00:00Z",
        },
    }
    collection.update_one.return_value = MagicMock(matched_count=1)
    collection.find_one.return_value = document

    response = client.patch(
        f"/api/control-panel/hotels/12/sources/{source_id}",
        headers={"Authorization": "Bearer token"},
        json={"status": "approved"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert collection.update_one.await_args.args[1]["$set"]["status"] == "approved"


def test_source_status_rejects_unknown_value(monkeypatch, tmp_path):
    collection, _ = configure_sources(monkeypatch, tmp_path)

    response = client.patch(
        f"/api/control-panel/hotels/12/sources/{ObjectId()}",
        headers={"Authorization": "Bearer token"},
        json={"status": "retired"},
    )

    assert response.status_code == 422
    collection.update_one.assert_not_awaited()


def test_delete_source_removes_file_and_metadata(monkeypatch, tmp_path):
    collection, _ = configure_sources(monkeypatch, tmp_path)
    monkeypatch.setattr(hotel_information_routes, "delete_source_vectors", lambda *_: None)
    source_id = ObjectId()
    file_path = tmp_path / "uploads" / "12" / f"{source_id}.md"
    file_path.parent.mkdir(parents=True)
    file_path.write_text("# Pool rules", encoding="utf-8")
    collection.find_one.return_value = {
        "_id": source_id,
        "hotel_id": 12,
        "file": {"file_path": file_path.relative_to(tmp_path).as_posix()},
    }
    collection.delete_one.return_value = MagicMock(deleted_count=1)

    response = client.delete(
        f"/api/control-panel/hotels/12/sources/{source_id}",
        headers={"Authorization": "Bearer token"},
    )

    assert response.status_code == 204
    assert not file_path.exists()
    collection.delete_one.assert_awaited_once_with(
        {"_id": source_id, "hotel_id": 12, "deleting": True},
    )


def test_delete_source_rejects_file_path_outside_storage_root(monkeypatch, tmp_path):
    collection, _ = configure_sources(monkeypatch, tmp_path)
    source_id = ObjectId()
    collection.find_one.return_value = {
        "_id": source_id,
        "hotel_id": 12,
        "file": {"file_path": "../outside.txt"},
    }

    response = client.delete(
        f"/api/control-panel/hotels/12/sources/{source_id}",
        headers={"Authorization": "Bearer token"},
    )

    assert response.status_code == 500
    collection.delete_one.assert_not_awaited()


def test_index_source_marks_missing_file_failed_with_actionable_error(monkeypatch, tmp_path):
    collection, _ = configure_sources(monkeypatch, tmp_path)
    source_id = ObjectId()
    collection.find_one.return_value = {
        "_id": source_id,
        "hotel_id": 12,
        "name": "Pool rules",
        "language": "en",
        "status": "approved",
        "file": {
            "file_path": f"12/{source_id}.md",
            "storage_version": 2,
        },
    }
    collection.update_one.return_value = MagicMock(matched_count=1)

    response = client.post(
        f"/api/control-panel/hotels/12/sources/{source_id}/index",
        headers={"Authorization": "Bearer token"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "The stored source file is missing. Re-upload it before indexing."
    )
    update = collection.update_one.await_args
    assert update.args[1]["$set"]["indexing.status"] == "failed"
    assert update.args[1]["$set"]["indexing.error"] == response.json()["detail"]


def test_index_source_resolves_legacy_path_from_configured_shared_root(monkeypatch, tmp_path):
    shared_root = tmp_path / "shared-uploads"
    legacy_root = tmp_path / "backend" / "data" / "hotel_information_uploads"
    source_id = ObjectId()
    shared_file = shared_root / "12" / f"{source_id}.md"
    shared_file.parent.mkdir(parents=True)
    shared_file.write_text("# Pool rules", encoding="utf-8")
    monkeypatch.setattr(hotel_information_routes, "HOTEL_INFORMATION_UPLOAD_DIR", shared_root)
    monkeypatch.setattr(hotel_information_routes, "LEGACY_HOTEL_INFORMATION_UPLOAD_DIR", legacy_root)
    monkeypatch.setattr(hotel_information_routes, "BASE_DIR", tmp_path / "backend")

    file_metadata = {
        "file_path": (legacy_root / "12" / f"{source_id}.md")
        .relative_to(tmp_path / "backend")
        .as_posix(),
    }

    assert hotel_information_routes._resolve_source_file(file_metadata) == shared_file.resolve()


def test_index_source_handles_file_disappearing_after_preflight(monkeypatch, tmp_path):
    collection, _ = configure_sources(monkeypatch, tmp_path)
    source_id = ObjectId()
    file_path = tmp_path / "uploads" / "12" / f"{source_id}.md"
    file_path.parent.mkdir(parents=True)
    file_path.write_text("# Pool rules", encoding="utf-8")
    collection.find_one.return_value = {
        "_id": source_id,
        "hotel_id": 12,
        "name": "Pool rules",
        "language": "en",
        "status": "approved",
        "file": {
            "file_path": f"12/{source_id}.md",
            "storage_version": 2,
        },
    }
    collection.update_one.return_value = MagicMock(matched_count=1)

    def fail_read(*_args):
        raise FileNotFoundError(file_path)

    monkeypatch.setattr(hotel_information_routes, "index_source", fail_read)
    response = client.post(
        f"/api/control-panel/hotels/12/sources/{source_id}/index",
        headers={"Authorization": "Bearer token"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "The stored source file is missing. Re-upload it before indexing."
    )
    assert collection.update_one.await_args_list[-1].args[1]["$set"]["indexing.status"] == "failed"


def test_delete_source_rejects_source_being_indexed(monkeypatch, tmp_path):
    collection, _ = configure_sources(monkeypatch, tmp_path)
    source_id = ObjectId()
    collection.find_one.return_value = {
        "_id": source_id,
        "hotel_id": 12,
        "indexing": {"status": "indexing"},
        "file": {
            "file_path": f"12/{source_id}.md",
            "storage_version": 2,
        },
    }

    response = client.delete(
        f"/api/control-panel/hotels/12/sources/{source_id}",
        headers={"Authorization": "Bearer token"},
    )

    assert response.status_code == 409
    collection.update_one.assert_not_awaited()
