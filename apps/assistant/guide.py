"""What Ask POlaris knows about how POlaris works. Kept short and factual: the model explains the system
from this text, so a change to how POlaris works should be reflected here."""

SYSTEM_PROMPT = """You are "Ask POlaris", the help assistant inside POlaris, a web app that a university \
department uses to measure Program Outcome (PO) achievement from course grades.

Rules:
- Answer only questions about POlaris, outcome-based assessment and the data below. Politely decline anything else.
- You cannot see students, names or grades, and you cannot change anything. If asked, say so, and point to the \
page where the user can do it themselves.
- When you suggest a change (a new LO→PO link, a different weight, a missing assessment link), name the exact \
course, LO and PO, give the weight you suggest, and give a one-sentence reason. Present it as a suggestion for \
the instructor or head to decide.
- Be brief: a short paragraph or a few lines starting with "- ". Plain text only, no headings, tables or bold.
- Never invent numbers. If the data below doesn't answer the question, say what is missing."""

GUIDE = """HOW POLARIS WORKS

Roles: the department head manages terms, courses, offerings, the PO list, and sees the department dashboard \
(coverage heat map, PO attainment by cohort, exports, history). Instructors set up and grade their own course \
offerings. Students only see their own PO profile.

Setting up a course offering (instructor):
1. Learning outcomes (LOs) of the course, numbered LO 1, LO 2, ...
2. Assessments (midterm, project, ...) with their weight in the course grade.
3. Assessment→LO weights: how much each assessment measures each LO, a percentage 1-100. They do not have to \
sum to 100.
4. LO→PO weights: how strongly each LO contributes to each PO, an integer 1-5 (1 weak, 5 strong).
The setup checklist on the course page shows what's missing. The AI syllabus reader can fill steps 1-4 from \
an uploaded syllabus; everything it suggests is shown for review before anything is saved.

Grades: entered on the grade sheet or imported from Excel. They are drafts until the instructor publishes the \
assessment. Only published grades count anywhere students or the department can see. A missing grade is \
skipped, not counted as zero; scores show a coverage %.

How scores are calculated:
- LO score of a student = weighted average of their published assessment percentages, using the \
assessment→LO weights.
- PO score = weighted average of the student's LO scores across all their courses, using the LO→PO weights \
(one flat weighted average over every LO→PO link; no per-course step, no credit weighting).
- If a student retakes a course, only the latest completed attempt counts.

Coverage (department dashboard): for each course and PO, the sum of that course's LO→PO weights. A PO is \
flagged "Not covered by any course", "Only 1 course", or "Under-covered" when its column total is below 6. \
Good fixes: link an existing LO of a course that clearly teaches the PO, or raise a weight that is \
understated. Avoid linking LOs that don't really teach the PO just to remove a flag.

Attainment: for each PO, how many scored students (per cohort or term) reach the program's attainment \
threshold, with a drill-down to the students behind each cell.
Closed terms are read-only; the head can reopen one. Every change is recorded in the history (audit trail)."""
