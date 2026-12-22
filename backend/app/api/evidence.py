"""Authenticated binary evidence upload endpoint for Edge devices."""

from __future__ import annotations

import io
import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from backend.app.api.deps import require_edge_device
from backend.app.core.config import settings

router = APIRouter(prefix="/evidence", tags=["Evidence"])

_ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".webp"}
_ALLOWED_MIME_TYPES = {
    "": None,
    "application/octet-stream": None,
    "image/jpeg": "jpeg",
    "image/jpg": "jpeg",
    "image/webp": "webp",
}
_EXT_TO_FORMAT = {
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".webp": "webp",
}
_FORMAT_TO_META = {
    "jpeg": ("jpg", "image/jpeg"),
    "webp": ("webp", "image/webp"),
}


def _validate_filename(raw_filename: str | None) -> str | None:
    """Reject traversal / control characters and unsupported extensions; return expected format or None."""
    if not raw_filename:
        return None
    if "\x00" in raw_filename or "/" in raw_filename or "\\" in raw_filename or ".." in raw_filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    ext = Path(raw_filename).suffix.lower()
    if ext and ext not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported evidence extension '{ext}'. Allowed: .jpg, .jpeg, .webp",
        )
    return _EXT_TO_FORMAT.get(ext)


def _detect_and_verify_image(raw_bytes: bytes) -> str:
    """Verify actual image magic bytes and structure for JPEG or WebP."""
    detected: str | None = None
    if len(raw_bytes) >= 4 and raw_bytes.startswith(b"\xff\xd8\xff"):
        detected = "jpeg"
    elif (
        len(raw_bytes) >= 16
        and raw_bytes[:4] == b"RIFF"
        and raw_bytes[8:12] == b"WEBP"
        and raw_bytes[12:16] in (b"VP8 ", b"VP8L", b"VP8X")
    ):
        detected = "webp"

    if detected is None:
        raise HTTPException(
            status_code=400,
            detail="Invalid image bytes: expected valid JPEG or WebP content",
        )

    # Full container structural check via Pillow when installed
    try:
        from PIL import Image, UnidentifiedImageError

        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                pil_fmt = (img.format or "").upper()
                img.verify()
            if (detected == "jpeg" and pil_fmt != "JPEG") or (
                detected == "webp" and pil_fmt != "WEBP"
            ):
                raise HTTPException(status_code=400, detail="Image header/format mismatch")
        except HTTPException:
            raise
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Corrupted or invalid image payload: {exc.__class__.__name__}",
            ) from exc
    except ImportError:
        # Lightweight structural sanity fallback if Pillow is absent
        if detected == "jpeg" and b"\xff\xd9" not in raw_bytes[2:]:
            raise HTTPException(status_code=400, detail="Truncated or invalid JPEG payload")

    return detected


@router.post("", status_code=201)
async def upload_evidence(
    file: Annotated[UploadFile, File()],
    _edge: Annotated[str, Depends(require_edge_device)],
) -> dict:
    """Accept authenticated multipart binary JPEG/WebP evidence from Edge devices."""
    expected_from_ext = _validate_filename(file.filename)

    declared_ct = (file.content_type or "").split(";")[0].strip().lower()
    if declared_ct not in _ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported content type '{declared_ct}'. Allowed: image/jpeg, image/webp",
        )
    expected_from_mime = _ALLOWED_MIME_TYPES[declared_ct]

    max_bytes = max(1, int(settings.evidence_max_upload_bytes))
    raw_bytes = await file.read(max_bytes + 1)
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty evidence file")
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Evidence file exceeds maximum allowed size ({max_bytes} bytes)",
        )

    detected_format = _detect_and_verify_image(raw_bytes)
    if expected_from_mime is not None and expected_from_mime != detected_format:
        raise HTTPException(
            status_code=415,
            detail="Uploaded image content does not match declared MIME type",
        )
    if expected_from_ext is not None and expected_from_ext != detected_format:
        raise HTTPException(
            status_code=415,
            detail="Uploaded image content does not match filename extension",
        )

    ext, canonical_ct = _FORMAT_TO_META[detected_format]
    target_dir = settings.resolve_path(settings.evidence_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    filename = f"ev_{int(time.time())}_{uuid.uuid4().hex[:12]}.{ext}"
    dest_path = target_dir / filename
    while dest_path.exists():
        filename = f"ev_{int(time.time())}_{uuid.uuid4().hex[:12]}.{ext}"
        dest_path = target_dir / filename

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(target_dir),
            prefix=".upload_",
            suffix=f".{ext}",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            tmp_file.write(raw_bytes)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, dest_path)
        tmp_path = None
    except OSError as exc:
        raise HTTPException(status_code=500, detail="Failed to store evidence file") from exc
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    return {
        "filename": filename,
        "evidence_url": f"/data/evidence/{filename}",
        "content_type": canonical_ct,
        "size_bytes": len(raw_bytes),
    }
