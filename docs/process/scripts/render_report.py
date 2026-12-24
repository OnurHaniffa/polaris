"""Markdown report → PDF (A4, no title page, large code).
Run from the repo root:  uv run --with markdown python docs/process/scripts/render_report.py"""

import html
import re
from pathlib import Path

import markdown
from weasyprint import HTML

ROOT = Path(__file__).resolve().parents[3]
FOLDER = ROOT / "docs/reports/cse311"
CSS = """
@page { size: A4; margin: 16mm 15mm; @bottom-right { content: counter(page); font-size: 9pt; } }
body { font-family: 'DejaVu Sans', sans-serif; font-size: 10pt; line-height: 1.4; color: #111; }
h2 { font-size: 14pt; color: #101e31; } h3 { font-size: 11.5pt; }
pre { font-family: 'DejaVu Sans Mono', monospace; font-size: 12.5pt; line-height: 1.25;
      white-space: pre-wrap; background: #f6f8fa; padding: 3mm; }
code { font-family: 'DejaVu Sans Mono', monospace; }
img { max-width: 100%; }
table { border-collapse: collapse; width: 100%; }
td, th { border: 0.4pt solid #bbb; padding: 1.2mm 2mm; text-align: left; vertical-align: top; }
a { color: #1f3a93; overflow-wrap: anywhere; }
blockquote { border: 1pt dashed #b02a37; color: #b02a37; margin: 3mm 0; padding: 0 3mm; }
"""


def include(match: re.Match) -> str:
    return f"<pre>{html.escape((ROOT / match[1]).read_text())}</pre>"


# Includes go in after the Markdown pass, so blank lines inside the YAML stay inside <pre>.
body = markdown.markdown((FOLDER / "report.md").read_text(), extensions=["tables", "nl2br"])
body = re.sub(r"<!-- include: (\S+) -->", include, body)
HTML(string=f"<style>{CSS}</style>{body}", base_url=f"{FOLDER}/").write_pdf(FOLDER / "report.pdf")
print(f"wrote {FOLDER / 'report.pdf'}")
