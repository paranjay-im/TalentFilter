import json
import os
from pathlib import Path
from typing import Optional

import magic
import structlog
from docx import Document
from pypdf import PdfReader

from app.config import get_settings
from app.schemas import Stage0Response

logger = structlog.get_logger()
settings = get_settings()


def detect_mime_type(file_path: Path) -> str:
    return magic.from_file(str(file_path), mime=True)


def parse_pdf(file_path: Path) -> Stage0Response:
    reader = PdfReader(str(file_path))
    texts = []
    warnings = []
    for i, page in enumerate(reader.pages):
        text = page.extract_text()
        if text:
            texts.append(text)
        else:
            warnings.append(f"Page {i + 1} extracted empty text")
    raw_text = "\n".join(texts)
    return Stage0Response(
        raw_text=raw_text,
        char_count=len(raw_text),
        extraction_method="pypdf",
        warnings=warnings,
    )


def parse_docx(file_path: Path) -> Stage0Response:
    doc = Document(str(file_path))
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    raw_text = "\n".join(paragraphs)
    return Stage0Response(
        raw_text=raw_text,
        char_count=len(raw_text),
        extraction_method="python-docx",
        warnings=[],
    )


def parse_txt(file_path: Path) -> Stage0Response:
    raw_text = file_path.read_text(encoding="utf-8", errors="replace")
    return Stage0Response(
        raw_text=raw_text,
        char_count=len(raw_text),
        extraction_method="text",
        warnings=[],
    )


def parse_document(file_path: Path) -> Stage0Response:
    mime = detect_mime_type(file_path)
    logger.info("Parsing document", path=str(file_path), mime=mime)

    if mime == "application/pdf":
        return parse_pdf(file_path)
    elif mime in (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/msword",
    ):
        return parse_docx(file_path)
    elif mime.startswith("text/"):
        return parse_txt(file_path)
    else:
        # Fallback by extension
        ext = file_path.suffix.lower()
        if ext == ".pdf":
            return parse_pdf(file_path)
        elif ext in (".docx", ".doc"):
            return parse_docx(file_path)
        elif ext == ".txt":
            return parse_txt(file_path)
        raise ValueError(f"Unsupported file type: {mime} / {ext}")


def get_job_upload_dir(job_id: str) -> Path:
    upload_dir = settings.UPLOADS_DIR / job_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    return upload_dir
