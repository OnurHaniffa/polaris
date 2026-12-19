"""The words we send to the model (OpenAI, see extraction.py). Bump PROMPT_VERSION on every edit or model
change: either is a behaviour change."""

from apps.catalog.selectors import active_po_set

PROMPT_VERSION = "2026-12-10.1"  # date + counter; stored on every job

SYSTEM_PROMPT = """\
You extract structured course information from a university course syllabus so that a
department can track Program Outcome scores. The syllabus may be in English or Turkish;
always answer in the syllabus's own language for descriptions and quotes.

Rules:
- Only report learning outcomes and assessments that the document actually contains.
  Never invent them. Every learning outcome and assessment must have a verbatim
  source_quote from the document.
- If the document is not a course syllabus, set is_course_syllabus to false and leave
  the lists empty.
- Number learning outcomes in the order the document lists them, starting at 1.
- course_weight_percent is the assessment's share of the final course grade as printed.
- measures_lo_numbers: fill it only from an explicit statement or table in the document,
  and set measures_stated_in_document to true. If the document is silent, propose the
  learning outcomes each assessment most plausibly measures and set it to false.
- course_po_contributions: copy the "contribution of the course to program outcomes"
  table if the document has one (levels 0-5). Otherwise return an empty list.
- lo_po_links: if the document maps learning outcomes to program outcomes, copy that
  mapping with stated_in_document true. Otherwise suggest links with
  stated_in_document false, using weights 1-5 where 5 means the learning outcome is a
  central, directly assessed part of the program outcome. Suggest only clear links,
  usually 1-3 per learning outcome. Never exceed the course-level contribution level
  for that program outcome when one is given. Give a one-sentence rationale per link.
- Put anything ambiguous or contradictory in warnings, in plain English."""


def format_po_list(offering) -> str:
    """'PO 1: <official description>' lines for the offering's program, from the active PO set."""
    po_set = active_po_set(offering.course.program)
    return "\n".join(f"PO {po.number}: {po.description}" for po in po_set.outcomes.order_by("number"))


def build_instruction(po_list_text: str) -> str:
    return (
        "The document above is the syllabus to read.\n\n"
        "These are the department's program outcomes. Use only these PO numbers:\n"
        f"<program_outcomes>\n{po_list_text}\n</program_outcomes>\n\n"
        "Extract the course information following your rules."
    )
