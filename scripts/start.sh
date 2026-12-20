#!/usr/bin/env bash
# Container entry point: migrate, then run the website and the Celery worker side by side.
#
# Why one container: on Railway each service has its own disk, and the worker has to read the
# syllabus file the website just saved. If either process exits, the other is stopped too, so
# the container exits and Railway restarts both. RUN_WORKER=0 starts the website alone.
set -euo pipefail

python manage.py migrate --noinput

pids=()
gunicorn config.wsgi --bind "0.0.0.0:${PORT:-8000}" --workers 2 --access-logfile - &
pids+=($!)
if [ "${RUN_WORKER:-1}" = "1" ]; then
  # One task at a time: a syllabus read is one long model call, and memory is small.
  # -B runs the beat scheduler inside this worker (CELERY_BEAT_SCHEDULE, e.g. the nightly export
  # cleanup). Fine with exactly one worker; a second worker would need beat in its own process.
  celery -A config worker -B --schedule /tmp/celerybeat-schedule --loglevel info --concurrency 1 &
  pids+=($!)
fi

trap 'kill -TERM "${pids[@]}" 2>/dev/null || true' TERM INT
set +e
wait -n
status=$?
kill -TERM "${pids[@]}" 2>/dev/null
wait
exit "$status"
