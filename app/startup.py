"""Start-up helpers: first-boot seeding of the knowledge directory and (background) indexing."""
import logging
import shutil
import threading
from pathlib import Path

log = logging.getLogger(__name__)


def seed_knowledge_dir(seed_dir: Path, target_dir: Path, extensions: tuple) -> int:
    """Copy the repository's documents into `target_dir`, but ONLY on first boot.

    "First boot" means `target_dir` holds no supported documents yet. After that the directory
    belongs to the admin (uploads/deletes), so documents deleted on purpose are never resurrected.
    Returns the number of files copied.
    """
    seed_dir, target_dir = Path(seed_dir), Path(target_dir)
    if seed_dir.resolve() == target_dir.resolve() or not seed_dir.is_dir():
        return 0
    if target_dir.is_dir() and any(p.suffix.lower() in extensions for p in target_dir.iterdir()):
        return 0
    target_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for src in sorted(seed_dir.iterdir()):
        if src.is_file() and src.suffix.lower() in extensions:
            shutil.copy2(src, target_dir / src.name)
            copied += 1
    log.info("Seeded %d document(s) from %s into %s", copied, seed_dir, target_dir)
    return copied


def start_indexing(app, services, background: bool) -> threading.Thread | None:
    """Index the knowledge directory. In background mode the server is reachable straight away
    and /api/health reports `indexing: true` until the work is finished."""
    state = app.extensions["indexing"]

    def work():
        state.set()
        try:
            log.info("Auto-ingest on start: %s", services.ingestion.ingest_directory())
        except Exception:  # never block or crash the server because indexing failed
            log.exception("Auto-ingest failed; fix the cause and call POST /api/documents/reindex")
        finally:
            state.clear()

    if not background:
        work()
        return None
    state.set()  # visible to health checks before the thread is scheduled
    thread = threading.Thread(target=work, name="auto-ingest", daemon=True)
    thread.start()
    return thread
