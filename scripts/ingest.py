"""CLI: index everything in knowledge_base/ into ChromaDB.  Usage: python -m scripts.ingest"""
import json

from app.config import Config
from app.services.container import build_services
from app.utils.logging_setup import setup_logging

if __name__ == "__main__":
    cfg = Config()
    setup_logging(cfg.log_level)
    cfg.validate()
    print(json.dumps(build_services(cfg).ingestion.ingest_directory(), indent=2))
