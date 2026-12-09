import io
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from openpyxl import Workbook

from apps.grading.upload import (
    CellProblem,
    column_letter,
    guess_mapping,
    normalise,
    parse_cell,
    read_table,
)

ASSESSMENTS = [
    SimpleNamespace(id=11, name="Midterm I"),
    SimpleNamespace(id=12, name="Project"),
    SimpleNamespace(id=13, name="Quiz 1"),
]


def as_file(data: bytes):
    return io.BytesIO(data)


# ---------- read_table ----------


def test_reads_utf8_comma_csv():
    rows = read_table(as_file("No,Ad\n2026-0001,Elif Yıldız\n".encode()))
    assert rows == [["No", "Ad"], ["2026-0001", "Elif Yıldız"]]


def test_reads_utf8_with_bom():
    rows = read_table(as_file("\ufeffNo,Ad\n1,Ö\n".encode("utf-8")))
    assert rows[0] == ["No", "Ad"]  # no invisible BOM glued to "No"


def test_reads_turkish_excel_csv():
    data = "Öğrenci No;Ad Soyad;Vize\r\n2026-0001;Şule Ağaç;85,5\r\n".encode("cp1254")
    assert read_table(as_file(data)) == [["Öğrenci No", "Ad Soyad", "Vize"], ["2026-0001", "Şule Ağaç", "85,5"]]


def test_reads_tab_separated():
    assert read_table(as_file(b"No\tMidterm\n1\t50\n"))[1] == ["1", "50"]


def test_pads_short_rows_and_drops_trailing_blank_rows():
    rows = read_table(as_file(b"a,b,c\n1\n\n,,\n"))
    assert rows == [["a", "b", "c"], ["1", "", ""]]


def test_reads_first_sheet_of_xlsx():
    book = Workbook()
    book.active.append(["No", "Midterm I"])
    book.active.append(["2026-0001", 90.0])  # Excel stores numbers as floats
    book.active.append(["2026-0002", 85.5])
    book.create_sheet("Ignored").append(["x"])
    buffer = io.BytesIO()
    book.save(buffer)
    assert read_table(as_file(buffer.getvalue())) == [["No", "Midterm I"], ["2026-0001", "90"], ["2026-0002", "85.5"]]


@pytest.mark.parametrize("data", [b"", b"only,a,header\n", b"PK\x03\x04garbage", b"\x00\x01\x02binary"])
def test_unreadable_files_raise_a_friendly_error(data):
    with pytest.raises(ValidationError):
        read_table(as_file(data))


def test_too_large_file_is_refused():
    with pytest.raises(ValidationError, match="5 MB"):
        read_table(as_file(b"a\n" + b"1\n" * (3 * 1024 * 1024)))


# ---------- matching ----------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("  Öğrenci  No.", "ogrenci no"),
        ("MIDTERM I", "midterm i"),
        ("İSİM", "isim"),
        ("quiz-1", "quiz 1"),
    ],
)
def test_normalise(text, expected):
    assert normalise(text) == expected


def test_guess_mapping_exact_names():
    mapping = guess_mapping(
        ["Student No", "Name", "Midterm I", "Project", "Quiz 1"], ASSESSMENTS, [["2026-0001", "Elif", "90", "80", "18"]]
    )
    assert mapping.student_col == 0
    assert mapping.assessment_cols == {2: 11, 3: 12, 4: 13}
    assert mapping.fuzzy_cols == frozenset()


def test_guess_mapping_fuzzy_names_are_flagged():
    mapping = guess_mapping(
        ["Öğrenci No", "Ad Soyad", "MIDTERM 1", "Proje", "quiz-1", "Notlar"],
        ASSESSMENTS,
        [["2026-0001", "Elif", "90", "80", "18", "geç"]],
    )
    assert mapping.assessment_cols == {2: 11, 3: 12, 4: 13}
    assert mapping.fuzzy_cols == frozenset({2, 3})  # "Notlar" stays unmatched


def test_student_column_found_from_values_when_header_is_unhelpful():
    mapping = guess_mapping(
        ["Name", "Code", "Midterm I"], ASSESSMENTS, [["Elif", "2026-0001", "90"], ["Ahmet", "2026-0002", "70"]]
    )
    assert mapping.student_col == 1


def test_no_student_column_means_none():
    assert guess_mapping(["Name", "Midterm I"], ASSESSMENTS, [["Elif", "90"]]).student_col is None


def test_each_assessment_used_once():
    mapping = guess_mapping(["No", "Midterm I", "Midterm 1"], ASSESSMENTS, [["2026-0001", "1", "2"]])
    assert list(mapping.assessment_cols.values()).count(11) == 1


def test_column_letters():
    assert [column_letter(i) for i in (0, 2, 25, 26, 27, 701)] == ["A", "C", "Z", "AA", "AB", "ZZ"]


# ---------- parse_cell ----------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("90", (Decimal("90"), False)),
        ("85,5", (Decimal("85.5"), False)),
        ("85.25", (Decimal("85.25"), False)),
        ("0", (Decimal("0"), False)),
        ("100", (Decimal("100"), False)),
        ("EX", (None, True)),
        ("ex", (None, True)),
        ("M", (None, True)),
        ("muaf", (None, True)),
        ("Excused", (None, True)),
    ],
)
def test_parse_cell_accepts(raw, expected):
    assert parse_cell(raw, Decimal("100"), "Midterm I") == expected


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("abc", "not_a_number"),
        ("NaN", "not_a_number"),
        ("Infinity", "not_a_number"),
        ("1.234,5", "not_a_number"),
        ("-1", "negative"),
        ("100.5", "above_max"),
        ("85.555", "too_precise"),
    ],
)
def test_parse_cell_rejects(raw, code):
    with pytest.raises(CellProblem) as info:
        parse_cell(raw, Decimal("100"), "Midterm I")
    assert info.value.code == code


def test_above_max_message_names_the_assessment():
    with pytest.raises(CellProblem, match="Max for Midterm I is 100."):
        parse_cell("105", Decimal("100.00"), "Midterm I")
