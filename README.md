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
cp .env.example .env                      # then ask the team for the shared dev ANTHROPIC_API_KEY (Sprint 5+)
docker compose up -d                      # Postgres + Redis
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run pre-commit install                 # ruff runs on every commit
uv run python manage.py runserver         # http://localhost:8000
uv run pytest                             # everything green?
```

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
