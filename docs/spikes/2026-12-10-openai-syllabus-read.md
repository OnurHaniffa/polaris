# First real syllabus read (OpenAI, 10 Dec 2026)

**What we ran:** the real `run_syllabus_extraction` Celery task (eager mode), on a scratch database seeded with
`seed_demo`, for the CSE 311 Fall 2026 offering, with `CSE 311 - Syllabus - Fall 2026.docx.pdf` (2 pages, 136 KB).
Model `gpt-5-mini` (the API reported `gpt-5-mini-2025-08-07`), reasoning effort medium, prompt `2026-12-10.1`.

| Result | Value |
|---|---|
| Job status | READY |
| Time | 31.5 s |
| Tokens | 2,223 in, 3,069 out (reasoning included) |
| Cost | **$0.0067** |
| Review page | Renders (HTTP 200) for the offering's instructor, all LOs and assessments shown |

## Checked by hand against the PDF

| What | Document says | Model returned | Right? |
|---|---|---|---|
| Course | CSE 311 "Software", 3 credits, 6 ECTS, English | Same | ✅ |
| Learning outcomes | 4, numbered 1–4 | 4, wording verbatim | ✅ |
| Assessments | Midterm I 25, Midterm II 25, Attendance & Participation & Preparation 10, Project (Presentations, Demo) – Final 40 | Same names and weights; kinds midterm, midterm, participation, project | ✅ |
| Which assessment measures which LO | Not stated | Proposed, and marked "not stated in document": midterms → LO 1, 2; participation → LO 2; project → LO 3, 4 | ✅ sensible, correctly labelled as suggestions |
| Course → PO contribution table | None in this syllabus | Empty list, plus a warning saying so | ✅ |
| LO → PO links | None in this syllabus | 10 suggestions, all marked AI-suggested with a one-line reason (below) | ✅ plausible, for the instructor to review |

**Suggested LO → PO links (weight 1–5):**

| LO | Suggestions |
|---|---|
| 1. Design choices & philosophy of SD practices | PO 4 Modern tools & IT (4), PO 2 Problem solving (3) |
| 2. Agile methodology & soft skills | PO 6 Teamwork (4), PO 10 Project, risk & change management (3), PO 7 Communication (2) |
| 3. Apply the skill-set on a team project | PO 6 Teamwork (5), PO 3 System design (3), PO 4 Modern tools & IT (3) |
| 4. Write a term report | PO 7 Communication (5), PO 8 Lifelong learning (2) |

**Warnings it raised:** no assessment-to-LO mapping in the document; no PO contribution table; and the ECTS table
lists the project as "1 week, 120 hours" while the weekly plan spreads it over several weeks. That last one is a
real inconsistency in the syllabus, not a model error.

## Verdict

Every fact that is in the document came back right, nothing was invented, and everything the model had to guess
is labelled as a guess. At under a cent per read, `gpt-5-mini` is good enough; no need for a bigger model.
One syllabus is not an accuracy measurement (the eval set, S5-05, was cut), so a second syllabus with a PO table
would be worth one more read before the demo.
