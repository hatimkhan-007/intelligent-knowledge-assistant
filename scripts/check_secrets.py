"""Pre-push safety scan: fails (exit 1) if the project folder contains anything that must not reach GitHub.

Usage (from the project folder):   python -m scripts.check_secrets
Checks:  Google API keys, private-key blocks, filled-in secret variables in committed files,
         and files/folders that must be git-ignored (.env, virtual environments, vector DB data).
It only prints file names and line numbers, never the secret itself.
"""
import fnmatch
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", "venv", ".venv", "env"}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".yaml", ".yml", ".json", ".js", ".mjs", ".jsx", ".ts", ".tsx",
                 ".sh", ".toml", ".cfg", ".ini", ".html", ".css", ".example", ""}
KEY_PATTERNS = {
    "Google API key": re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    "Private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
SECRET_ASSIGN = re.compile(r"^\s*(GEMINI_API_KEY|ADMIN_API_KEY|SECRET_KEY)\s*=\s*([^\s#]+)", re.M)
PLACEHOLDERS = {"change-me", "dev-only-change-me", "dev-admin-key", "offline", ""}
MUST_BE_IGNORED = [".env", ".env.production", ".env.local", "venv", ".venv", "node_modules", "data/chroma"]


def ignored_patterns() -> list[str]:
    gi = ROOT / ".gitignore"
    if not gi.exists():
        return []
    return [ln.strip().rstrip("/") for ln in gi.read_text().splitlines()
            if ln.strip() and not ln.startswith("#") and not ln.startswith("!")]


def is_ignored(rel: str, patterns: list[str]) -> bool:
    parts = rel.split("/")
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(parts[-1], p) or p in parts[:-1]
               or rel.startswith(p + "/") for p in patterns)


DUMMY_MARKERS = ("DUMMY", "TESTKEY", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")   # fake keys used by the redaction tests


def scan() -> list[str]:
    problems: list[str] = []
    patterns = ignored_patterns()
    for name in MUST_BE_IGNORED:
        if not is_ignored(name, patterns) and not is_ignored(name + "/x", patterns):
            problems.append(f".gitignore does not cover '{name}'")
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT).as_posix()
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts) and path.is_dir():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts[:-1]):
            continue
        if not path.is_file():
            continue
        if path.name.startswith(".env") and path.name != ".env.example":
            problems.append(f"{rel}: environment file present; make sure it is git-ignored and never uploaded")
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES or path.stat().st_size > 2_000_000:
            continue
        if is_ignored(rel, patterns):
            continue
        text = path.read_text(errors="ignore")
        for label, rx in KEY_PATTERNS.items():
            for m in rx.finditer(text):
                if any(marker in m.group(0) for marker in DUMMY_MARKERS):
                    continue
                problems.append(f"{rel}:{text[:m.start()].count(chr(10)) + 1}: looks like a {label}")
        if path.name != "check_secrets.py" and not rel.startswith("tests/"):
            for m in SECRET_ASSIGN.finditer(text):
                if m.group(2).strip("'\"") not in PLACEHOLDERS:
                    problems.append(f"{rel}:{text[:m.start()].count(chr(10)) + 1}: {m.group(1)} has a real-looking value")
    return problems


if __name__ == "__main__":
    found = scan()
    for p in found:
        print("PROBLEM:", p)
    print("OK: nothing sensitive found." if not found else f"{len(found)} problem(s) found. Fix them before pushing.")
    sys.exit(1 if found else 0)
