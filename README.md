# POlaris

A web system that manages and maintains every student's Program Outcome (PO) scores.
Team project for CSE 311 Software and CSE 321 Data Systems, Fall 2026, Acıbadem University.

Start with [`POLARIS-PROJECT-SPEC.md`](POLARIS-PROJECT-SPEC.md). It is the single source of truth for
what we build and how: product, scoring method, data model, process, sprint plan and backlog.

## Setup

You need [uv](https://docs.astral.sh/uv/) and Docker.

```bash
git clone https://github.com/OnurHaniffa/polaris.git && cd polaris
uv sync                                   # installs Python 3.13 if needed + all packages
cp .env.example .env                      # OPENAI_API_KEY only for real syllabus reads; tests never need it
docker compose up -d                      # Postgres + Redis
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run pre-commit install                 # ruff runs on every commit
uv run python manage.py runserver         # http://localhost:8000
uv run pytest                             # everything green?
```

### Demo data

```bash
uv run python manage.py seed_demo              # the CSE demo department from spec Appendix B
uv run python manage.py seed_demo --with-bme   # the same, plus a fictional Biomedical Engineering program
```

The command prints the persona logins at the end. The BME program is made-up demo data ("Demo POs
(fictional)"), there so you can try switching programs: a head who belongs to more than one program
gets a program picker in the header, and the department pages follow the program picked there.
Production only has the CSE program.

### Background tasks

Locally, tasks run inside the web request (`CELERY_EAGER=True`), so you don't need a worker. To try the
real worker, set `CELERY_EAGER=False` in `.env` and run it in a second terminal:

```bash
uv run celery -A config worker -l info --pool solo      # --pool solo avoids a macOS fork() crash
uv run celery -A config call apps.core.tasks.ping --args='["from my laptop"]'   # the worker logs "pong from my laptop"
```

In production the container runs the website and the worker side by side (`scripts/start.sh`), so the
worker can read files the website just saved. Services queue work with `apps.core.jobs.enqueue_on_commit`,
never `task.delay()`, so a task is only sent once the database change it needs is committed.

## A few features worth knowing about

- **Teaching assistants.** On a course offering, the instructor or the head can add an assistant by
  email (the account has to exist already). An assistant enters draft grades for that offering only;
  they can't publish or change the course setup.
- **Syllabus from OBS.** Instead of uploading a file, an instructor can paste the link of the course's
  public page on `obs.acibadem.edu.tr`. POlaris fetches the page, keeps the text, and sends it through
  the same syllabus reader and review screen. If OBS is down, upload the PDF instead.
- **Language.** The header has an English/Turkish switcher. English is the default, and Turkish turns
  on only when someone picks it. The Turkish translation is partial: only a few pages are done so far.
- **Sentry.** Production settings report errors to Sentry when `SENTRY_DSN` is set (see
  `.env.example`). Without it, Sentry stays off.
