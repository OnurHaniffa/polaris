# Final demo runbook

Final demo: 29–30 December 2026, on production at
<https://web-production-153e9.up.railway.app>.

## Production state

We checked production read-only on 27 December:

- `/healthz` returned 200.
- `rebuild_scores --check` reported 0 mismatches.
- The database has only the CSE program, 126 users (2 heads, 5 instructors,
  121 students) and 15 course offerings.

That is what the demo needs, so we are not reseeding production. The spec
§13.3 checklist still says "reseeded the day before"; we dropped that step.

## Script and logins

The demo script (minute by minute: who presents, which persona is on screen,
what happens) is in [`POLARIS-PROJECT-SPEC.md` §13.3](../../POLARIS-PROJECT-SPEC.md#133-final-demo-tue-29--wed-30-dec).
Follow it from there, including its "before the demo" checklist.

Persona logins (head, instructor, student) are in the team's private channel.
Never put passwords in this repository, the reports or the slides.

## Before the demo

- [ ] Health check returns 200:
      `curl -s -o /dev/null -w '%{http_code}\n' https://web-production-153e9.up.railway.app/healthz`
- [ ] `python manage.py rebuild_scores --check` on production prints
      `0 mismatches`.
- [ ] Read one syllabus on production to make sure the OpenAI key still has
      credit. The finished job is also the fallback if the live read is slow.
- [ ] Backup video of the whole script ready on a laptop and a USB stick, and
      test-played.

## Known limits

- Password-reset and reminder emails only reach the server log, because
  production uses the console email backend. Don't promise an email on screen.
- OBS may be down (it was in planned maintenance on 27 December). Use the PDF
  upload for the live syllabus read, not the OBS link.
- Opening a planned term refreshes every student's stored scores in the
  background (#72). Give the worker a minute before showing that term on the
  department dashboard.

## If something goes wrong

If the live syllabus read is slow or fails, open the job that already finished
(see above). If production itself is down, play the backup video. Don't debug
in front of the graders.
