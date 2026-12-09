"""Writes seed/grades/messy.csv (Windows-1254, semicolons) and messy.xlsx from the same rows.

Run once with `uv run python seed/grades/make_messy.py` and commit the outputs. The rows are
written here instead of by hand because a text editor would silently save the CSV as UTF-8,
and the point of this file is to be what Turkish Excel actually produces."""

from pathlib import Path

from openpyxl import Workbook

HERE = Path(__file__).resolve().parent

ROWS = [
    ["Öğrenci No", "Ad Soyad", "MIDTERM 1", "Proje", "quiz-1", "Notlar"],
    ["2026-0001", "Elif Yıldız", "90", "80", "18", ""],
    ["2026-0002", "Ahmet Kaya", "85,5", "88", "15", "geç teslim"],
    ["2026-0003", "Zeynep Arslan", "M", "-5", "abc", ""],
    ["2026-0004", "Mert Çelik", "105", "55", "9,5", ""],
    ["2026-0005", "Selin Koç", "100", "92", "20", ""],
    ["2026-0005", "Selin Koç", "100", "92", "20", "tekrar"],
    ["", "", "", "", "", ""],
    ["2026-9999", "Hayalet Öğrenci", "70", "70", "10", ""],
]


def as_excel_value(text: str):
    """What Excel would store: numbers as numbers (85,5 typed in Turkish Excel is the number 85.5)."""
    try:
        number = float(text.replace(",", "."))
    except ValueError:
        return text or None
    return int(number) if number.is_integer() else number


def main() -> None:
    lines = [";".join(row) for row in ROWS]
    (HERE / "messy.csv").write_bytes(("\r\n".join(lines) + "\r\n").encode("cp1254"))

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Notlar"
    for row in ROWS:
        values = [row[0], row[1], *(as_excel_value(v) for v in row[2:5]), row[5] or None]
        sheet.append(values)
    workbook.save(HERE / "messy.xlsx")


if __name__ == "__main__":
    main()
