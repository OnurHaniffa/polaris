# Velocity

Velocity = points of the stories that met the Definition of Done in that sprint (spec §9.5). Partly done
stories count zero and carry over with their full estimate.

**Counting rule for Sprints 0–3.** A story counts in the sprint in which it was merged to `develop` with
its tests and lint green. Two DoD items are not counted for these sprints: "working on staging", because
there was no hosted environment until 10 Nov (production on Railway), and "reviewed by a teammate",
because several stories were pushed straight to `develop` without a pull request. Dates come from the
merge commits.

| Sprint | Dates | Planned | Completed | Carried over | What was completed |
|---|---|---|---|---|---|
| 0 | 16–18 Oct | 12 | **0** | all 12 | Setup stories finished on 19–20 Oct (count in Sprint 1) and 29 Oct (Sprint 2) |
| 1 | 19–25 Oct | 28 | **6** | the ten S1 stories (28), S0-02, S0-05, S0-06 | S0-01 (1), S0-03 (3), S0-04 (2). The domain code was merged on 23 Oct (#4) without tests, so the S1 stories count in Sprint 2 |
| 2 | 26 Oct–1 Nov | 31 | **65** | S2-08 (5), S0-02 (2), S0-06 (1) | S0-05 (3); all ten S1 stories (28) once their tests landed on 29 Oct (#6–#10); S2-01, S2-02, S2-03, S2-04, S2-05, S2-06, S2-07, S2-09 (26); S3-02 and S3-03 merged early on Sun 1 Nov (8) |
| 3 | 2–8 Nov | 28 | **18** | S3-06 (2), S2-08 (5) | S3-01 (5), S3-04 (3), S3-05 (5), S3-07 (2), S3-08 (3) |
| 4 | 9–15 Nov | 15 | **9** | S4-03 (5), S4-04 (2), S4-05 (2) | S4-01 diagrams (3), S4-02 CSE 321 checkpoint (3) and S5-01 CSE 311 checkpoint (3): both checkpoints were one joint session on 12 Nov. Pushed straight to `develop`, not through pull requests. Production on Railway since 10 Nov |
| 5 | 16–22 Nov | 15 | **0** | everything | Paused: midterms |
| 6 | 23–29 Nov | 24 | **0** | everything | Paused: midterms and other courses |
| 7 | 30 Nov–6 Dec | 23 | **0** | everything | Paused. The feature-complete milestone (6 Dec) was missed |
| 8 | 7–13 Dec | 38 (re-planned) | **31** | | 7 stories (board, 24 Dec). Work resumed 9 Dec; from now on every story goes through a pull request with CI green |
| 9 | 14–20 Dec | — | **30** | | From the board, 24 Dec |
| 10 | 21–27 Dec | — | **15** (to 25 Dec) | | S7-06 (3), S7-07 (2), S8-01 (2), S8-04 (3), S8-03 (5) |

**Average velocity, Sprints 0–3: 22 points per sprint** (89 of 99 planned points done). The Sprint 1
forecast was 24.

**Sprints 4–7 honestly.** Sprint 4 delivered the checkpoint (9 points). Then nothing was merged for
three weeks (12 Nov to 8 Dec): midterms and other courses took the team's time, and the repository
history shows the gap. Average over Sprints 0–7: 12 points per sprint.

## Re-plan, 9 Dec

Twelve days of building were left before the feature freeze (Mon 21 Dec) and the backlog still held
about 120 points, against a measured pace of about 22 a week. So we kept the plan's order and cut it
to about 38 points, chosen so the final demo shows the three features the brief names as worth more
than the basics (student reports, syllabus upload, bulk grade ingestion):

| Keep, in this order | Points |
|---|---|
| S4-03 bulk grade upload | 5 |
| S4-04 baseline bug fixes | 2 |
| AI syllabus reader core: S5-02, S5-03, S5-04, S6-01, S6-02, S6-03 | 26 |
| S7-04 student profile v2 | 5 |
| S9-01, S9-02 final reports | 6 |

**Cut:** S5-05 extraction eval, S6-04 suggested weights, S6-05 attainment, S7-01 coverage, S7-02
filters, S7-03 exports, S7-05 audit viewer, S7-06 end-to-end tests, S7-07 accessibility pass, S4-05
process evidence (folded into the final CSE 311 report), and all Tier 2 stories (S8-01 to S8-04, S9-03
to S9-07). They stay on the backlog as "after the course". S2-08 and S3-06 (VPS deploys) are replaced
by the Railway production that has run since 10 Nov. The Sprint 10 freeze-week stories stay as planned.

**What the numbers show.** Sprint 1 looks empty because code was merged before its tests. The work
landed in Sprint 2 instead, which is why Sprint 2 is 65. Retro action: a story's tests go in the same
pull request as its code, so velocity shows up in the sprint where the work happened.

![Velocity chart](velocity.png)

Regenerate the chart with the other figures: `./scripts/figures.sh`
