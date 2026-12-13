"""Gunicorn settings used by Render:  gunicorn wsgi:app -c gunicorn.conf.py

ONE worker process on purpose:
  * ChromaDB's local (file based) store must not be written by several processes at once.
  * The rate limiter keeps its counters in memory, so it is only accurate with one process.
Concurrency comes from threads (requests mostly wait on the Gemini API, so threads scale well).
"""
import os

bind = f"0.0.0.0:{os.getenv('PORT', '10000')}"      # Render injects PORT (default 10000)
workers = int(os.getenv("GUNICORN_WORKERS", "1"))   # deliberately NOT WEB_CONCURRENCY
threads = int(os.getenv("GUNICORN_THREADS", "4"))
worker_class = "gthread"
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))  # a chat call may retry + fall back to a 2nd model
graceful_timeout = 30
keepalive = 5

# The app writes its own access line (with request id and latency); everything goes to stdout/stderr,
# which Render captures as the service logs.
accesslog = None
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info").lower()
