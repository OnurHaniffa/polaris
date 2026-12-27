"""Read gradebook files and work out what an upload would change (T1.1).

Nothing in this module writes to the database. `dry_run` reads the offering once, then
hands plain data to `plan`, which is a pure function: same rows + same mapping + same
context always give the same report. That's what makes the golden-file tests possible.
"""

from __future__ import annotations

import csv
import difflib
import io
import re
import unicodedata
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError

from .models import Grade

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
EXCUSED_TOKENS = {"ex", "m", "muaf", "excused", "mazeretli"}
STUDENT_HEADER_TOKENS = {"student", "ogrenci", "no", "number", "numara", "numarasi", "id", "sid"}
STUDENT_NUMBER_RE = re.compile(r"^\d{4}-\d{4}$|^\d{6,12}$")
FUZZY_CUTOFF = 0.75
TWO_PLACES = Decimal("0.01")


# ---------- reading files ----------


def read_table(file) -> list[list[str]]:
    """Return the file as rows of stripped strings, header first, all rows the same width.

    Accepts CSV (UTF-8, UTF-8 with BOM, or Windows-1254 as written by Turkish Excel; comma,
    semicolon or tab separated) and XLSX (first sheet only). Raises ValidationError with a
    message the instructor can act on."""
    file.seek(0)
    data = file.read()
    if isinstance(data, str):
        data = data.encode("utf-8")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValidationError("The file is larger than 5 MB. Remove extra sheets or columns and try again.")
    if data[:4] == b"PK\x03\x04":
        rows = _read_xlsx(data)
    elif b"\x00" in data[:4096]:
        raise ValidationError("This file isn't a CSV or Excel (.xlsx) file.")
    else:
        rows = _read_csv(_decode(data))

    rows = [[_clean(cell) for cell in row] for row in rows]
    while rows and not any(rows[-1]):
        rows.pop()
    if len(rows) < 2:
        raise ValidationError("The file needs a header row and at least one student row.")
    if len(rows) - 1 > MAX_ROWS:
        raise ValidationError(f"The file has more than {MAX_ROWS} rows.")
    width = max(len(row) for row in rows)
    return [row + [""] * (width - len(row)) for row in rows]


def _decode(data: bytes) -> str:
    # utf-8-sig also reads plain UTF-8; it just drops a BOM if Excel wrote one.
    # cp1254 (Turkish Windows) can decode any byte, so it must be the last resort.
    for encoding in ("utf-8-sig", "cp1254"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValidationError("We couldn't read the text in this file. Save it as CSV UTF-8 and try again.")


def _read_csv(text: str) -> list[list[str]]:
    first_line = text.split("\n", 1)[0]
    # Turkish Excel writes ";" because "," is the decimal separator. Pick whichever
    # separator appears most often in the header line.
    delimiter = max((";", ",", "\t"), key=first_line.count)
    if first_line.count(delimiter) == 0:
        delimiter = ","
    return list(csv.reader(io.StringIO(text), delimiter=delimiter))


def _read_xlsx(data: bytes) -> list[list[str]]:
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (zipfile.BadZipFile, InvalidFileException, KeyError, OSError, ValueError) as exc:
        raise ValidationError("This Excel file couldn't be opened. Save it again as .xlsx.") from exc
    try:
        sheet = workbook.worksheets[0]
        return [[_cell_to_str(value) for value in row] for row in sheet.iter_rows(values_only=True)]
    finally:
        workbook.close()


def _cell_to_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # Excel stores 90 as 90.0
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _clean(cell: str) -> str:
    return cell.replace(" ", " ").strip()  # Excel pads with non-breaking spaces


def column_letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA. Used for cell references like C14."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


# ---------- matching columns ----------


def normalise(text: str) -> str:
    """'  Öğrenci  No.' -> 'ogrenci no'. Case-, accent- and punctuation-insensitive."""
    text = text.replace("İ", "i").replace("ı", "i")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = re.sub(r"[^0-9a-z]+", " ", text)
    return " ".join(text.split())


@dataclass(frozen=True)
class ColumnMapping:
    student_col: int | None
    assessment_cols: dict[int, int] = field(default_factory=dict)  # column index -> assessment id
    fuzzy_cols: frozenset[int] = frozenset()  # matched by similarity, not exactly

    def to_dict(self) -> dict:
        return {
            "student_col": self.student_col,
            "assessment_cols": {str(col): aid for col, aid in sorted(self.assessment_cols.items())},
            "fuzzy_cols": sorted(self.fuzzy_cols),
        }

    @classmethod
    def from_dict(cls, data: dict) -> ColumnMapping:
        return cls(
            student_col=data["student_col"],
            assessment_cols={int(col): aid for col, aid in data["assessment_cols"].items()},
            fuzzy_cols=frozenset(data.get("fuzzy_cols", [])),
        )


def guess_mapping(header: Sequence[str], assessments: Iterable, sample_rows: Sequence[Sequence[str]] = ()) -> ColumnMapping:
    """First guess at which column is which. The instructor confirms it on the next screen.

    Student-number column: header words like "no", "öğrenci", "student" (+1 point) plus the share
    of sample values that look like student numbers (up to +1). Best column scoring >= 0.8 wins.
    Assessment columns: exact match after `normalise`, then the closest name with difflib
    (similarity >= 0.75). Each assessment is used at most once."""
    scores = []
    for col, title in enumerate(header):
        header_hit = 1.0 if set(normalise(title).split()) & STUDENT_HEADER_TOKENS else 0.0
        values = [row[col] for row in sample_rows if col < len(row) and row[col]]
        value_hit = sum(bool(STUDENT_NUMBER_RE.match(v)) for v in values) / len(values) if values else 0.0
        scores.append((header_hit + value_hit, col))
    best_score, best_col = max(scores, default=(0.0, None))
    student_col = best_col if best_score >= 0.8 else None

    free_names = {normalise(a.name): a.id for a in assessments}
    assessment_cols: dict[int, int] = {}
    fuzzy: set[int] = set()
    candidates = [col for col in range(len(header)) if col != student_col and header[col]]

    for col in candidates:  # pass 1: exact
        name = normalise(header[col])
        if name in free_names:
            assessment_cols[col] = free_names.pop(name)
    for col in candidates:  # pass 2: closest remaining
        if col in assessment_cols:
            continue
        match = difflib.get_close_matches(normalise(header[col]), list(free_names), n=1, cutoff=FUZZY_CUTOFF)
        if match:
            assessment_cols[col] = free_names.pop(match[0])
            fuzzy.add(col)
    return ColumnMapping(student_col, assessment_cols, frozenset(fuzzy))


# ---------- parsing one cell ----------


class CellProblem(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def fmt(value: Decimal | None) -> str:
    """Decimal -> shortest plain string: 90.00 -> '90', 85.50 -> '85.5'. None -> ''."""
    if value is None:
        return ""
    return format(value.normalize(), "f")


def parse_cell(raw: str, max_score: Decimal, assessment_name: str) -> tuple[Decimal | None, bool]:
    """'85,5' -> (85.5, False); 'EX' / 'M' / 'muaf' / 'excused' -> (None, True).
    Raises CellProblem with a code: not_a_number, negative, above_max, too_precise."""
    if normalise(raw) in EXCUSED_TOKENS:
        return None, True
    text = raw.replace(" ", "")
    if "," in text and "." not in text:
        text = text.replace(",", ".")  # Turkish decimal comma
    try:
        value = Decimal(text)
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite():
        raise CellProblem("not_a_number", f"“{raw}” is not a number. Use a number, EX for excused, or leave the cell empty.")
    if value < 0:
        raise CellProblem("negative", "Scores can't be negative.")
    if value > max_score:
        raise CellProblem("above_max", f"Max for {assessment_name} is {fmt(max_score)}.")
    if value != value.quantize(TWO_PLACES):
        raise CellProblem("too_precise", "Use at most two decimal places.")
    return value, False


# ---------- the dry-run report ----------


@dataclass(frozen=True)
class AssessmentInfo:
    id: int
    name: str
    max_score: Decimal


@dataclass(frozen=True)
class EnrollmentInfo:
    id: int
    student_number: str
    name: str


@dataclass(frozen=True)
class UploadContext:
    """Everything `plan` needs from the database, as plain data."""

    assessments: dict[int, AssessmentInfo]  # id -> info
    enrollments: dict[str, EnrollmentInfo]  # student number -> info
    grades: dict[tuple[int, int], tuple[Decimal | None, bool]]  # (assessment id, enrollment id) -> (score, excused)


@dataclass(frozen=True)
class GradeChange:
    cell: str
    student_number: str
    enrollment_id: int
    assessment_id: int
    assessment_name: str
    kind: str  # "create" | "update" | "unchanged"
    old_score: Decimal | None
    old_excused: bool
    new_score: Decimal | None
    new_excused: bool


@dataclass(frozen=True)
class CellError:
    cell: str
    student_number: str
    assessment_name: str
    raw: str
    code: str
    message: str


@dataclass(frozen=True)
class RowIssue:
    rows: tuple[int, ...]
    student_number: str
    code: str  # "duplicate" | "missing_student_number" (errors), "not_enrolled" (warning)
    message: str

    @property
    def is_error(self) -> bool:
        return self.code != "not_enrolled"


@dataclass(frozen=True)
class DryRunReport:
    changes: tuple[GradeChange, ...]
    cell_errors: tuple[CellError, ...]
    row_issues: tuple[RowIssue, ...]
    missing_students: tuple[str, ...]  # enrolled, but not in the file
    empty_cells: int

    @property
    def creates(self) -> list[GradeChange]:
        return [c for c in self.changes if c.kind == "create"]

    @property
    def updates(self) -> list[GradeChange]:
        return [c for c in self.changes if c.kind == "update"]

    @property
    def unchanged(self) -> list[GradeChange]:
        return [c for c in self.changes if c.kind == "unchanged"]

    @property
    def errors(self) -> list[RowIssue]:
        return [i for i in self.row_issues if i.is_error]

    @property
    def warnings(self) -> list[RowIssue]:
        return [i for i in self.row_issues if not i.is_error]

    @property
    def has_blocking_errors(self) -> bool:
        return bool(self.cell_errors or self.errors)

    def summary(self) -> dict[str, int]:
        return {
            "create": len(self.creates),
            "update": len(self.updates),
            "unchanged": len(self.unchanged),
            "excused": sum(c.new_excused for c in self.changes if c.kind != "unchanged"),
            "empty": self.empty_cells,
            "cell_errors": len(self.cell_errors),
            "row_errors": len(self.errors),
            "not_enrolled": len(self.warnings),
            "missing": len(self.missing_students),
        }

    def to_dict(self, *, include_ids: bool = True) -> dict:
        def change(c: GradeChange) -> dict:
            data = {
                "cell": c.cell,
                "student_number": c.student_number,
                "assessment": c.assessment_name,
                "kind": c.kind,
                "old": fmt(c.old_score),
                "old_excused": c.old_excused,
                "new": fmt(c.new_score),
                "new_excused": c.new_excused,
            }
            if include_ids:
                data |= {"enrollment_id": c.enrollment_id, "assessment_id": c.assessment_id}
            return data

        return {
            "summary": self.summary(),
            "changes": [change(c) for c in self.changes],
            "cell_errors": [asdict(e) for e in self.cell_errors],
            "row_issues": [
                {"rows": list(i.rows), "student_number": i.student_number, "code": i.code, "message": i.message}
                for i in self.row_issues
            ],
            "missing_students": list(self.missing_students),
            "empty_cells": self.empty_cells,
        }

    @classmethod
    def from_dict(cls, data: dict) -> DryRunReport:
        """Rebuild a stored report (needs include_ids=True)."""

        def dec(text: str) -> Decimal | None:
            return Decimal(text) if text else None

        return cls(
            changes=tuple(
                GradeChange(
                    cell=c["cell"],
                    student_number=c["student_number"],
                    enrollment_id=c["enrollment_id"],
                    assessment_id=c["assessment_id"],
                    assessment_name=c["assessment"],
                    kind=c["kind"],
                    old_score=dec(c["old"]),
                    old_excused=c["old_excused"],
                    new_score=dec(c["new"]),
                    new_excused=c["new_excused"],
                )
                for c in data["changes"]
            ),
            cell_errors=tuple(CellError(**e) for e in data["cell_errors"]),
            row_issues=tuple(
                RowIssue(rows=tuple(i["rows"]), student_number=i["student_number"], code=i["code"], message=i["message"])
                for i in data["row_issues"]
            ),
            missing_students=tuple(data["missing_students"]),
            empty_cells=data["empty_cells"],
        )


def load_context(offering) -> UploadContext:
    """Three queries: assessments, enrolled students, existing grades."""
    assessments = {a.id: AssessmentInfo(a.id, a.name, a.max_score) for a in offering.assessments.all()}
    enrollments = {
        e.student.student_number: EnrollmentInfo(e.id, e.student.student_number, e.student.get_full_name())
        for e in offering.enrollments.filter(status="enrolled").select_related("student")
        if e.student.student_number
    }
    grades = {
        (g.assessment_id, g.enrollment_id): (g.score, g.is_excused)
        for g in Grade.objects.filter(assessment__offering=offering).only("assessment_id", "enrollment_id", "score", "is_excused")
    }
    return UploadContext(assessments, enrollments, grades)


def dry_run(rows: Sequence[Sequence[str]], mapping: ColumnMapping, offering) -> DryRunReport:
    """What would happen if this file were confirmed now. Reads, never writes."""
    return plan(rows, mapping, load_context(offering))


def plan(rows: Sequence[Sequence[str]], mapping: ColumnMapping, ctx: UploadContext) -> DryRunReport:
    if mapping.student_col is None:
        raise ValidationError("Choose the column that holds student numbers.")
    missing_assessments = set(mapping.assessment_cols.values()) - set(ctx.assessments)
    if missing_assessments:
        raise ValidationError(
            "An assessment mapped in this upload no longer exists. Return to Match columns and map the file again."
        )
    col = mapping.student_col
    body = list(enumerate(rows[1:], start=2))  # spreadsheet row numbers: the header is row 1

    # Pass 1: who appears where. Duplicates block both rows: we can't know which one is right.
    appearances: dict[str, list[int]] = {}
    issues: list[RowIssue] = []
    for number, row in body:
        if not any(row):
            continue
        student_number = row[col]
        if not student_number:
            issues.append(RowIssue((number,), "", "missing_student_number", f"Row {number} has values but no student number."))
            continue
        appearances.setdefault(student_number, []).append(number)
    duplicates = {sn for sn, where in appearances.items() if len(where) > 1}
    for sn in duplicates:
        where = appearances[sn]
        issues.append(
            RowIssue(
                tuple(where),
                sn,
                "duplicate",
                f"Student {sn} appears on rows {', '.join(map(str, where))}. Keep one row per student.",
            )
        )

    # Pass 2: every mapped cell of every usable row.
    changes: list[GradeChange] = []
    cell_errors: list[CellError] = []
    empty = 0
    columns = sorted(mapping.assessment_cols.items())
    for number, row in body:
        if not any(row):
            continue
        student_number = row[col]
        if not student_number or student_number in duplicates:
            continue
        enrollment = ctx.enrollments.get(student_number)
        if enrollment is None:
            issues.append(
                RowIssue(
                    (number,),
                    student_number,
                    "not_enrolled",
                    f"{student_number} (row {number}) is not enrolled in this course. Row skipped.",
                )
            )
            continue
        for column, assessment_id in columns:
            assessment = ctx.assessments[assessment_id]
            raw = row[column]
            cell = f"{column_letter(column)}{number}"
            if not raw:
                empty += 1
                continue
            try:
                score, excused = parse_cell(raw, assessment.max_score, assessment.name)
            except CellProblem as problem:
                cell_errors.append(CellError(cell, student_number, assessment.name, raw, problem.code, problem.message))
                continue
            old_score, old_excused = ctx.grades.get((assessment_id, enrollment.id), (None, False))
            if old_score is None and not old_excused:
                kind = "create"
            elif (old_score, old_excused) == (score, excused):
                kind = "unchanged"
            else:
                kind = "update"
            changes.append(
                GradeChange(
                    cell,
                    student_number,
                    enrollment.id,
                    assessment_id,
                    assessment.name,
                    kind,
                    old_score,
                    old_excused,
                    score,
                    excused,
                )
            )

    missing = sorted(set(ctx.enrollments) - set(appearances))
    issues.sort(key=lambda issue: issue.rows[0])
    return DryRunReport(tuple(changes), tuple(cell_errors), tuple(issues), tuple(missing), empty)
