"""Upload validation and path-traversal protection for PDF resumes."""

from __future__ import annotations

import re
from pathlib import Path

_SAFE_STEM_RE = re.compile(r"[^A-Za-z0-9_-]+")


def validate_pdf_upload(
    *,
    filename: str,
    data: bytes,
    max_mb: int = 10,
) -> str:
    """Validate PDF extension, magic bytes, and size limit; return sanitized stem."""
    if not filename or Path(filename).suffix.lower() != ".pdf":
        raise ValueError("Only .pdf files are permitted.")
    if not data:
        raise ValueError("Uploaded PDF file is empty.")
    max_bytes = max_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise ValueError(f"Uploaded PDF exceeds maximum size limit of {max_mb} MB.")
    if not data[:8].lstrip().startswith(b"%PDF-"):
        raise ValueError("Uploaded file does not have a valid %PDF- header.")

    stem = Path(filename).name
    stem = Path(stem).stem
    clean = _SAFE_STEM_RE.sub("_", stem).strip("_")[:40]
    return clean or "resume"
