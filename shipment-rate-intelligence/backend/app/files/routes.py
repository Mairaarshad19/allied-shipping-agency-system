import hashlib
import os
import re
from pathlib import Path
from urllib.parse import quote, unquote
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from ..read_models import json_safe
from ..write_routes import _context, _transaction

router = APIRouter()

_FILE_TYPES = {
    "pdf": ("application/pdf", lambda data: data.startswith(b"%PDF-")),
    "png": ("image/png", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
    "jpg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
    "jpeg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
}
_STORAGE_KEY_PATTERN = re.compile(r"^[0-9a-f]{32}\.bin$")
_MAX_FILENAME_LENGTH = 500
_DEFAULT_MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def _upload_settings() -> tuple[set[str], int]:
    configured_types = os.getenv("DOCUMENT_ALLOWED_TYPES", "pdf,png,jpg")
    allowed_types = {
        value.strip().lower().lstrip(".")
        for value in configured_types.split(",")
        if value.strip()
    }
    if not allowed_types or not allowed_types.issubset(_FILE_TYPES):
        raise RuntimeError("DOCUMENT_ALLOWED_TYPES must contain supported values: pdf, png, jpg, jpeg.")
    if "jpeg" in allowed_types:
        allowed_types.add("jpg")

    try:
        max_upload_bytes = int(os.getenv("DOCUMENT_MAX_UPLOAD_BYTES", str(_DEFAULT_MAX_UPLOAD_BYTES)))
    except ValueError as error:
        raise RuntimeError("DOCUMENT_MAX_UPLOAD_BYTES must be a positive integer.") from error
    if max_upload_bytes <= 0:
        raise RuntimeError("DOCUMENT_MAX_UPLOAD_BYTES must be a positive integer.")
    return allowed_types, max_upload_bytes


def _storage_root() -> Path:
    configured_path = (
        os.getenv("DOCUMENT_STORAGE_DIR")
        or os.getenv("STORAGE_LOCAL_PATH")
        or "/app/storage"
    )
    storage_path = Path(configured_path).expanduser()
    storage_path.mkdir(parents=True, exist_ok=True)
    return storage_path.resolve(strict=True)


def _filename_extension(filename: str) -> str:
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    return basename.rsplit(".", 1)[-1].lower() if "." in basename else ""


def _safe_download_filename(filename: str) -> str:
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    safe_name = "".join(
        character
        for character in basename
        if ord(character) >= 32 and ord(character) != 127 and character not in "/\\"
    ).strip(" .")
    return safe_name or "download"


def _content_disposition(filename: str) -> str:
    safe_name = _safe_download_filename(filename)
    fallback = re.sub(r"[^A-Za-z0-9._-]", "_", safe_name).strip(".") or "download"
    return f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{quote(safe_name, safe="")}'


def _write_file(content: bytes, storage_root: Path) -> tuple[str, Path]:
    storage_key = f"{uuid4().hex}.bin"
    file_path = (storage_root / storage_key).resolve()
    if file_path.parent != storage_root:
        raise RuntimeError("Generated file path is outside the configured storage directory.")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    file_descriptor = os.open(file_path, flags, 0o600)
    complete = False
    try:
        with os.fdopen(file_descriptor, "wb") as stored_file:
            stored_file.write(content)
        complete = True
    finally:
        if not complete:
            file_path.unlink(missing_ok=True)
    return storage_key, file_path


def _stored_file_path(storage_root: Path, storage_key: str) -> Path | None:
    if not _STORAGE_KEY_PATTERN.fullmatch(storage_key):
        return None
    try:
        file_path = (storage_root / storage_key).resolve(strict=True)
    except FileNotFoundError:
        return None
    if file_path.parent != storage_root or not file_path.is_file():
        return None
    return file_path


@router.post("/jobs/{job_id}/documents/{document_id}/file", status_code=201)
async def upload_document_file(
    job_id: UUID,
    document_id: UUID,
    request: Request,
    file: UploadFile = File(...),
    status: str = Header(default="draft", alias="X-Version-Status"),
    notes: str | None = Header(default=None, alias="X-Notes"),
):
    allowed_types, max_upload_bytes = _upload_settings()
    filename = file.filename
    if not filename or "\x00" in filename:
        raise HTTPException(status_code=400, detail="A valid filename is required.")
    if len(filename) > _MAX_FILENAME_LENGTH:
        raise HTTPException(status_code=422, detail="Filename must be 500 characters or fewer.")

    extension = _filename_extension(filename)
    normalized_extension = "jpg" if extension == "jpeg" else extension
    content = await file.read(max_upload_bytes + 1)
    if len(content) > max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the configured {max_upload_bytes}-byte upload limit.",
        )
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if status not in {"draft", "sent_for_review", "approved", "final"}:
        raise HTTPException(status_code=422, detail="Invalid document status.")
    if notes is not None:
        notes = unquote(notes)[:2000] or None
    if normalized_extension not in allowed_types:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type. Allowed extensions: {', '.join(sorted(allowed_types))}.",
        )
    mime, signature_check = _FILE_TYPES[normalized_extension]
    if not signature_check(content):
        raise HTTPException(status_code=415, detail="File contents do not match the filename extension.")

    db, claims = _context(request)
    storage_root = _storage_root()
    stored_path: Path | None = None
    record_created = False
    try:
        with _transaction(db, claims, request, "Uploaded document file") as connection:
            document = connection.execute(
                """
                SELECT id
                FROM documents
                WHERE org_id = %s AND job_id = %s AND id = %s
                FOR KEY SHARE
                """,
                (claims.org_id, job_id, document_id),
            ).fetchone()
            if document is None:
                raise HTTPException(status_code=404, detail="Document not found.")

            storage_key, stored_path = _write_file(content, storage_root)
            row = connection.execute(
                """
                INSERT INTO document_versions
                    (org_id, document_id, filename, mime, size_bytes, sha256, storage_key, status, uploaded_by, notes)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, version_no, filename, mime, size_bytes, sha256, status, created_at
                """,
                (
                    claims.org_id,
                    document_id,
                    filename,
                    mime,
                    len(content),
                    hashlib.sha256(content).hexdigest(),
                    storage_key,
                    status,
                    claims.user_id,
                    notes,
                ),
            ).fetchone()
        record_created = True
    finally:
        if stored_path is not None and not record_created:
            stored_path.unlink(missing_ok=True)
    return JSONResponse(status_code=201, content=json_safe(dict(row)))


@router.get("/jobs/{job_id}/documents/{document_id}/file")
def download_document_file(job_id: UUID, document_id: UUID, request: Request):
    db, claims = _context(request)
    with _transaction(db, claims, request, None) as connection:
        row = connection.execute(
            """
            SELECT v.storage_key, v.filename
            FROM documents d
            JOIN document_versions v
              ON v.org_id = d.org_id AND v.document_id = d.id
            WHERE d.org_id = %s AND d.job_id = %s AND d.id = %s
              AND v.storage_key ~ '^[0-9a-f]{32}\\.bin$'
            ORDER BY v.version_no DESC
            LIMIT 1
            """,
            (claims.org_id, job_id, document_id),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Document file not found.")

    storage_root = _storage_root()
    stored_path = _stored_file_path(storage_root, row["storage_key"])
    if stored_path is None:
        raise HTTPException(status_code=404, detail="Document file not found.")
    return FileResponse(
        stored_path,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": _content_disposition(row["filename"]),
            "X-Content-Type-Options": "nosniff",
        },
    )
