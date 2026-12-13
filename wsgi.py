"""WSGI entry point.

Production (Render):  gunicorn wsgi:app -c gunicorn.conf.py
Local development:    python wsgi.py        (Flask dev server, debug only when FLASK_ENV=development)
"""
import os
import sys

from app import create_app

app = create_app()

if __name__ == "__main__":
    cfg = app.config["APP_CONFIG"]
    if cfg.env != "development":
        sys.exit("Refusing to start the Flask development server with FLASK_ENV="
                 f"{cfg.env}. Use: gunicorn wsgi:app -c gunicorn.conf.py")
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", 5000)), debug=True)
