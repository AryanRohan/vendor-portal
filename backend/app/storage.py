"""Storage interface and strict upload validation (PDF, JPG, PNG up to 10 MB)."""
from pathlib import Path, PurePosixPath
import re
from typing import Protocol
from uuid import uuid4

from app.config import settings
from app.errors import AppError

ALLOWED_TYPES: dict[str, tuple[str, tuple[bytes, ...]]] = {
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
}


class Storage(Protocol):
    def save(self, key: str, data: bytes) -> None: ...
    def read(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str | Path | None = None):
        self.root = Path(root or settings.upload_dir).resolve()

    def _path(self, key: str) -> Path:
        target = (self.root / key).resolve()
        if not target.is_relative_to(self.root):
            raise AppError(400, "invalid_path", "Invalid storage key")
        return target

    def save(self, key: str, data: bytes) -> None:
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def read(self, key: str) -> bytes:
        target = self._path(key)
        if not target.exists():
            raise AppError(404, "not_found", "File not found")
        return target.read_bytes()

    def delete(self, key: str) -> None:
        target = self._path(key)
        if target.exists():
            target.unlink()


storage: Storage = LocalStorage()


def sanitize_filename(raw: str | None) -> str:
    name = PurePosixPath((raw or "document").replace("\\", "/")).name
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", name).strip()
    return (name or "document")[:150]


def validate_upload(filename: str | None, content_type: str | None, data: bytes) -> tuple[str, str, str]:
    clean_name = sanitize_filename(filename)
    ext = Path(clean_name).suffix.lower()
    if ext not in ALLOWED_TYPES:
        raise AppError(422, "invalid_file_type", "Only PDF, JPG, and PNG files are allowed")
    expected_mime, signatures = ALLOWED_TYPES[ext]
    if content_type and content_type.split(";")[0].strip().lower() != expected_mime:
        raise AppError(422, "invalid_file_type", "File content type does not match its extension")
    if len(data) == 0:
        raise AppError(422, "empty_file", "Uploaded file is empty")
    if len(data) > settings.max_upload_bytes:
        raise AppError(422, "file_too_large", "File exceeds the 10 MB limit")
    if not any(data.startswith(sig) for sig in signatures):
        raise AppError(422, "invalid_file_type", "File contents do not match PDF, JPG, or PNG format")
    return clean_name, expected_mime, f"{uuid4().hex}{ext}"
