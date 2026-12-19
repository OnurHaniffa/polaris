import io

import pytest
from docx import Document
from PIL import Image

from apps.ingestion.files import (
    DOCX,
    JPEG,
    MAX_SYLLABUS_BYTES,
    PDF,
    PNG,
    TEXT,
    WEBP,
    UnsupportedFile,
    check_upload,
    docx_to_text,
    prepare_document,
    sniff_media_type,
)


def image_bytes(fmt: str, size=(100, 50)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, format=fmt)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (b"%PDF-1.7\n", PDF),
        (image_bytes("PNG")[:16], PNG),
        (image_bytes("JPEG")[:16], JPEG),
        (image_bytes("WEBP")[:16], WEBP),
    ],
)
def test_sniff_by_magic_bytes(head, expected):
    assert sniff_media_type(head) == expected


@pytest.mark.parametrize("head", [b"MZ\x90\x00", b"\x00\x00\x00\x18ftypheic", b"Hello, plain text", b""])
def test_unsupported_types_are_rejected(head):
    with pytest.raises(UnsupportedFile, match="PDF, Word"):
        sniff_media_type(head)


def make_docx(path):
    doc = Document()
    doc.add_paragraph("Learning Outcomes")
    doc.add_paragraph("1. Apply the skill-set on a team project.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Midterm I", "25%"
    merged = table.cell(1, 0).merge(table.cell(1, 1))
    merged.text = "Total 100%"
    doc.add_paragraph("Weekly topics follow.")
    doc.save(path)


def test_docx_text_keeps_reading_order_and_tables(tmp_path):
    make_docx(tmp_path / "s.docx")
    assert docx_to_text(tmp_path / "s.docx") == (
        "Learning Outcomes\n1. Apply the skill-set on a team project.\nMidterm I | 25%\nTotal 100%\n\nWeekly topics follow."
    )


def test_prepare_docx_becomes_utf8_text(tmp_path):
    make_docx(tmp_path / "s.docx")
    prepared = prepare_document(tmp_path / "s.docx", tmp_path)
    assert prepared.media_type == TEXT
    assert "Midterm I | 25%" in prepared.path.read_text(encoding="utf-8")


def test_sniff_recognises_docx_inside_the_zip(tmp_path):
    make_docx(tmp_path / "s.docx")
    assert sniff_media_type((tmp_path / "s.docx").read_bytes()[:16], path=tmp_path / "s.docx") == DOCX


def test_large_photo_is_downscaled_and_rotated(tmp_path):
    image = Image.new("RGB", (4000, 3000), "white")
    exif = image.getexif()
    exif[0x0112] = 6  # EXIF orientation: rotate 90° (portrait phone photo)
    image.save(tmp_path / "photo.jpg", exif=exif)
    prepared = prepare_document(tmp_path / "photo.jpg", tmp_path)
    assert prepared.media_type == JPEG
    with Image.open(prepared.path) as result:
        assert result.size == (1500, 2000)  # rotated upright, long side 2000


def test_pdf_is_passed_through_untouched(tmp_path):
    (tmp_path / "s.pdf").write_bytes(b"%PDF-1.7\nbody")
    prepared = prepare_document(tmp_path / "s.pdf", tmp_path)
    assert (prepared.path, prepared.media_type) == (tmp_path / "s.pdf", PDF)


def test_oversized_file_is_refused(tmp_path):
    big = tmp_path / "big.pdf"
    with big.open("wb") as handle:
        handle.write(b"%PDF-1.7\n")
        handle.truncate(MAX_SYLLABUS_BYTES + 1)
    with pytest.raises(UnsupportedFile, match="20 MB"):
        prepare_document(big, tmp_path)


class FakeUpload(io.BytesIO):
    def __init__(self, data: bytes):
        super().__init__(data)
        self.size = len(data)


def test_check_upload_accepts_docx_and_rejects_other_zips(tmp_path):
    make_docx(tmp_path / "s.docx")
    assert check_upload(FakeUpload((tmp_path / "s.docx").read_bytes())) == DOCX
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("ppt/presentation.xml", "<x/>")
    with pytest.raises(UnsupportedFile):
        check_upload(FakeUpload(buffer.getvalue()))
