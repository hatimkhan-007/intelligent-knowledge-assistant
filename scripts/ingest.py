"""CLI: synchronise knowledge_docs/ with ChromaDB (new/changed files indexed,
unchanged skipped, deleted files removed).

Usage:
    python -m scripts.ingest            index the knowledge base
    python -m scripts.ingest --reset    wipe the vector DB first (needed after changing the
                                        embedding model or EMBEDDING_DIMENSIONS)
"""
import json
import sys

import chromadb

from app.config import Config
from app.services.container import build_services
from app.utils.logging_setup import setup_logging

if __name__ == "__main__":
    cfg = Config()
    setup_logging(cfg.log_level)
    cfg.validate()
    if "--reset" in sys.argv and cfg.chroma_dir.exists():
        # Done before build_services, which would refuse to open a mismatched collection.
        client = chromadb.PersistentClient(path=str(cfg.chroma_dir))
        try:
            client.delete_collection(cfg.chroma_collection)
            print(f"Deleted collection '{cfg.chroma_collection}'.")
        except Exception:  # collection did not exist yet
            pass
    print(json.dumps(build_services(cfg).ingestion.ingest_directory(), indent=2))
