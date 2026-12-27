"""Tenant-authorized local document uploads with strict size and type limits."""
import hashlib
import os
import re
from urllib.parse import unquote
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from .read_models import json_safe
from .write_routes import _context, _transaction

router = APIRouter(tags=["documents"])
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_TYPES = {"application/pdf", "image/jpeg", "image/png"}
SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._ -]")


def _storage_root() -> Path:
    root = Path(os.getenv("STORAGE_LOCAL_PATH", "./storage")).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


@router.post("/documents/{document_id}/upload", status_code=201)
async def upload_document(document_id: UUID, request: Request):
    db, claims = _context(request)
    mime = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if mime not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="Upload a PDF, JPEG, or PNG file.")
    filename = SAFE_FILENAME.sub("_", Path(unquote(request.headers.get("x-file-name", "document"))).name).strip(" .")[:180]
    if not filename:
        raise HTTPException(status_code=422, detail="A valid filename is required.")
    status = request.headers.get("x-version-status", "draft")
    if status not in {"draft", "sent_for_review", "approved", "final"}:
        raise HTTPException(status_code=422, detail="Invalid document status.")
    notes = unquote(request.headers.get("x-notes", ""))[:2000] or None
    declared = request.headers.get("content-length")
    if declared:
        try:
            if int(declared) > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="File size is limited to 20 MB.")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid Content-Length header.") from exc
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File size is limited to 20 MB.")
    data = bytes(chunks)
    if not data:
        raise HTTPException(status_code=422, detail="File must contain at least 1 byte.")
    signatures = {"application/pdf": b"%PDF-", "image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}
    if not data.startswith(signatures[mime]):
        raise HTTPException(status_code=415, detail="The file contents do not match the selected file type.")
    digest = hashlib.sha256(data).hexdigest()
    key = f"{claims.org_id}/{uuid4().hex}/{filename}"
    root = _storage_root()
    path = (root / key).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(status_code=422, detail="Invalid filename.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    try:
        with _transaction(db, claims, request, "Upload document file") as connection:
            document = connection.execute(
                "SELECT job_id FROM documents WHERE org_id=%s AND id=%s", (claims.org_id, document_id)
            ).fetchone()
            if document is None:
                raise HTTPException(status_code=404, detail="Document not found.")
            row = connection.execute(
                """INSERT INTO document_versions
                   (org_id,document_id,filename,mime,size_bytes,sha256,storage_key,status,uploaded_by,notes)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   RETURNING id,version_no,filename,mime,size_bytes,sha256,storage_key,status,created_at""",
                (claims.org_id, document_id, filename, mime, len(data), digest, key, status, claims.user_id, notes),
            ).fetchone()
        return json_safe(dict(row))
    except Exception:
        path.unlink(missing_ok=True)
        raise


@router.get("/document-versions/{version_id}/download")
def download_document(version_id: UUID, request: Request):
    db, claims = _context(request)
    with _transaction(db, claims, request, None) as connection:
        row = connection.execute(
            """SELECT v.filename,v.mime,v.storage_key FROM document_versions v
               WHERE v.org_id=%s AND v.id=%s""", (claims.org_id, version_id)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Document file not found.")
    if not row["storage_key"].startswith(f"{claims.org_id}/"):
        raise HTTPException(status_code=404, detail="Document file is unavailable.")
    root = _storage_root()
    path = (root / row["storage_key"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="Document file is unavailable.")
    return FileResponse(path, media_type=row["mime"], filename=row["filename"], content_disposition_type="attachment")
