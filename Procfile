# Migrations run here, before the server starts: railway.json's pre-deploy step
# was skipped in production (2026-12-28) and the new code met the old schema.
# With nothing pending it takes a second or two.

# Threads, not workers: requests mostly wait on the database, and the cache
# (rate limits, maintenance state) lives in the process, so it stays one process.
web: python manage.py migrate --noinput && gunicorn bemoctezuna_recordsAPI.wsgi:application --bind 0.0.0.0:${PORT:-8000} --worker-class gthread --workers 1 --threads 8
