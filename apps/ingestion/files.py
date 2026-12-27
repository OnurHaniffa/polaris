"""Turn an uploaded syllabus into something the model can read (spec §7.3).

The file type is decided by the first bytes of the file, never by its extension: a renamed
.exe called syllabus.pdf must be rejected, and a phone photo saved as .JPG.jpeg must work."""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

MAX_SYLLABUS_BYTES = 20 * 1024 * 1024
MAX_IMAGE_SIDE = 2000

PDF = "application/pdf"
PNG = "image/png"
JPEG = "image/jpeg"
WEBP = "image/webp"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TEXT = "text/plain"  # what a DOCX becomes before it is sent

UNSUPPORTED = "Please upload a PDF, Word (.docx), PNG, JPG or WEBP file. Other formats: export as PDF or JPG first."


class UnsupportedFile(ValueError):
    """Shown to the instructor as-is."""


def sniff_media_type(head: bytes, *, path: Path | None = None) -> str:
    """Media type from magic bytes. `head` = the first 16+ bytes. DOCX needs `path` to look inside the zip."""
    if head.startswith(b"%PDF-"):
        return PDF
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if head.startswith(b"\xff\xd8\xff"):
        return JPEG
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return WEBP
    if head.startswith(b"PK\x03\x04") and path is not None:
        try:
            with zipfile.ZipFile(path) as archive:
                if "word/document.xml" in archive.namelist():
                    return DOCX
        except zipfile.BadZipFile:
            pass
    raise UnsupportedFile(UNSUPPORTED)


def check_upload(uploaded_file) -> str:
    """Used by SyllabusUploadForm: size and type check on the uploaded file object."""
    if uploaded_file.size > MAX_SYLLABUS_BYTES:
        raise UnsupportedFile("The file is larger than 20 MB. Upload only the syllabus pages.")
    uploaded_file.seek(0)
    head = uploaded_file.read(16)
    uploaded_file.seek(0)
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(uploaded_file) as archive:
                is_docx = "word/document.xml" in archive.namelist()
        except zipfile.BadZipFile:
            is_docx = False
        finally:
            uploaded_file.seek(0)
        if is_docx:
            return DOCX
        raise UnsupportedFile(UNSUPPORTED)
    return sniff_media_type(head)


def docx_to_text(path: Path) -> str:
    """Paragraphs and tables in reading order. Table rows become 'cell | cell | cell' lines,
    which is how assessment-weight tables survive the conversion."""
    from docx import Document
    from docx.table import Table

    lines: list[str] = []
    for block in Document(str(path)).iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                cells: list[str] = []
                for cell in row.cells:
                    text = " ".join(cell.text.split())
                    if not cells or cells[-1] != text:  # merged cells repeat their text
                        cells.append(text)
                lines.append(" | ".join(cells))
            lines.append("")
        else:
            text = block.text.strip()
            if text:
                lines.append(text)
    return "\n".join(lines).strip()


def downscale_image(data: bytes, media_type: str) -> bytes:
    """Phone photos: fix EXIF rotation and shrink to 2000 px on the long side. Same accuracy, fewer tokens."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as image:
        image = ImageOps.exif_transpose(image)
        image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
        out = io.BytesIO()
        fmt = {PNG: "PNG", JPEG: "JPEG", WEBP: "WEBP"}[media_type]
        if fmt == "JPEG" and image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        image.save(out, format=fmt, **({"quality": 90} if fmt != "PNG" else {}))
        return out.getvalue()


@dataclass(frozen=True)
class PreparedDocument:
    path: Path
    media_type: str


def prepare_document(source: Path, workdir: Path) -> PreparedDocument:
    """Return a file `extract_syllabus` can send as-is. DOCX → UTF-8 text file; images → downscaled copy."""
    if source.stat().st_size > MAX_SYLLABUS_BYTES:
        raise UnsupportedFile("The file is larger than 20 MB. Upload only the syllabus pages.")
    if source.suffix.lower() == ".txt":
        return PreparedDocument(source, TEXT)
    with source.open("rb") as handle:
        head = handle.read(16)
    media_type = sniff_media_type(head, path=source)
    if media_type == DOCX:
        text = docx_to_text(source)
        if not text:
            raise UnsupportedFile("This Word file has no text in it.")
        target = workdir / "syllabus.txt"
        target.write_text(text, encoding="utf-8")
        return PreparedDocument(target, TEXT)
    if media_type in {PNG, JPEG, WEBP}:
        target = workdir / f"syllabus.{media_type.split('/')[1]}"
        target.write_bytes(downscale_image(source.read_bytes(), media_type))
        return PreparedDocument(target, media_type)
    return PreparedDocument(source, media_type)
