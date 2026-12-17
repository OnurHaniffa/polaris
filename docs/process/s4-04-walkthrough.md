# S4-04: demo path walkthrough (17 Dec 2026)

Walked the demo path by hand on `develop`, with a fresh `seed_demo --reset` database, as head,
instructor and student (Elif Yıldız). Looked for error pages, wrong numbers, dead buttons and
unclear messages.

| Area | Role | Result |
|---|---|---|
| My courses, setup checklist | instructor | OK. CSE 221 Fall 2026 shows 3/5 and "8 errors", which matches the Mapping page |
| Mapping checks | instructor | OK. 4 × L001 and 4 × L002 are the 8 errors; 2 × L003 are warnings and are not counted |
| Grades: publish / unpublish | instructor | OK |
| Bulk grade upload | instructor | OK |
| Syllabus upload (no API key locally) | instructor | OK, the error message is readable |
| Department overview | head | OK |
| Student profile (PO 1 = 85.0, PO 2 = 82.9) | student | OK |

**Bugs found:** none. The baseline (B1–B12) needs no fixes, so S4-04 is closed.

**Ideas, not bugs:** Mapping check rows could link to the page that fixes them (the weights pages).

**Not covered:** the syllabus reader end to end (needs `OPENAI_API_KEY` on Railway, owned by Onur),
and production, which still runs the 12 Nov code.
