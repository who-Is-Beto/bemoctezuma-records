# Migrations run as Railway's pre-deploy step (railway.json), before the new
# version takes traffic: the app never runs against a schema that doesn't
# match its models. A failed migration stops the deploy; the old one keeps serving.

# Threads, not workers: requests mostly wait on the database, and the cache
# (rate limits, maintenance state) lives in the process, so it stays one process.
web: gunicorn bemoctezuna_recordsAPI.wsgi:application --bind 0.0.0.0:${PORT:-8000} --worker-class gthread --workers 1 --threads 8
