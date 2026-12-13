"""Document loading, validation, text extraction, cleaning, chunking and metadata (PDF + TXT).

Pipeline for one file:
    load()   validate the file, read its bytes once, compute a SHA-256 content hash
    parse()  extract text (page by page for PDFs), clean it, split it into overlapping chunks
Chunks never cross a page boundary, so every chunk of a PDF has exactly one page number.
"""
import codecs
import hashlib
import io
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader

from app.errors import DocumentError, NotFoundError

log = logging.getLogger(__name__)

_BREAKS = ("\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f​‎‏﻿­]")
_HYPHEN_BREAK = re.compile(r"(\w)-\n([a-z])")
_TITLE_MAX = 120
_PAGE_NUMBER = re.compile(r"^(page\s+)?\d+(\s*(of|/)\s*\d+)?$")


# ---------------------------------------------------------------- text helpers
def clean_text(text: str) -> str:
    """Normalise extracted text so chunks embed well and read cleanly."""
    text = unicodedata.normalize("NFKC", text)           # ligatures, full-width forms, nbsp
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", "\n")
    text = _CONTROL_CHARS.sub("", text)
    text = _HYPHEN_BREAK.sub(r"\1\2", text)              # "exam-\nple" -> "example"
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def readable_ratio(text: str) -> float:
    """Share of characters that are letters/digits/spaces/punctuation (low = garbled or binary)."""
    if not text:
        return 0.0
    ok = sum(1 for ch in text if ch.isalnum() or ch.isspace() or ch in ".,;:!?-'\"()[]/%&@#$+=*_")
    return ok / len(text)


def split_text(text: str, size: int, overlap: int) -> list[str]:
    """Split on natural boundaries where possible; always makes forward progress."""
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            window_start = start + size // 2
            for sep in _BREAKS:
                idx = text.rfind(sep, window_start, end)
                if idx != -1:
                    end = idx + len(sep)
                    break
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        nxt = end - overlap
        if nxt > 0 and not text[nxt - 1].isspace():
            # Don't start the next chunk in the middle of a word: move to the next word start.
            for i in range(nxt, end):
                if text[i].isspace():
                    nxt = i + 1
                    break
        start = max(nxt, start + 1)
    return chunks


def _strip_repeated_lines(pages: list[str]) -> list[str]:
    """Remove running headers/footers/page numbers: lines present on most pages."""
    if len(pages) < 3:
        return pages

    def key(line: str) -> str:
        # Page-number lines ("3", "Page 3", "Page 3 of 10") are all the same boilerplate;
        # any other line only counts if it repeats exactly, so real content is never removed.
        norm = line.strip().lower()
        return "<page-number>" if _PAGE_NUMBER.match(norm) else norm

    counts: dict[str, int] = {}
    for page in pages:
        for k in {key(l) for l in page.split("\n") if l.strip() and len(l.strip()) <= 80}:
            counts[k] = counts.get(k, 0) + 1
    limit = max(3, int(len(pages) * 0.6))
    boilerplate = {k for k, n in counts.items() if n >= limit}
    if not boilerplate:
        return pages
    return ["\n".join(l for l in page.split("\n") if key(l) not in boilerplate) for page in pages]


# ---------------------------------------------------------------- data objects
@dataclass
class RawDocument:
    filename: str
    file_type: str          # "pdf" | "txt"
    data: bytes
    content_hash: str       # SHA-256 of the file bytes

    @property
    def size_bytes(self) -> int:
        return len(self.data)


@dataclass
class ProcessedDocument:
    filename: str
    file_type: str
    content_hash: str
    size_bytes: int
    page_count: int
    title: str
    chunks: list[dict]                       # [{"text": str, "page": int | None}]
    warnings: list[str] = field(default_factory=list)

    def metadata(self) -> dict:
        """Document-level metadata stored next to every chunk (Chroma allows only str/int/float/bool)."""
        meta = {"content_hash": self.content_hash, "file_type": self.file_type,
                "page_count": self.page_count, "size_bytes": self.size_bytes}
        if self.title:
            meta["title"] = self.title
        return meta


# ---------------------------------------------------------------- processor
class DocumentProcessor:
    def __init__(self, chunk_size: int, chunk_overlap: int, allowed: tuple[str, ...],
                 max_file_bytes: int = 10 * 1024 * 1024):
        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.allowed = allowed
        self.max_file_bytes = max_file_bytes

    @property
    def chunk_config(self) -> str:
        """Part of the 'is this already indexed?' check: changing it re-indexes documents."""
        return f"{self.chunk_size}/{self.chunk_overlap}"

    def is_supported(self, name: str) -> bool:
        return Path(name).suffix.lower() in self.allowed

    # ---- stage 1: load + validate ----------------------------------------
    def load(self, path: Path) -> RawDocument:
        path = Path(path)
        if not self.is_supported(path.name):
            raise DocumentError(f"Unsupported file type '{path.suffix or 'none'}'. Use PDF or TXT.")
        if not path.exists() or not path.is_file():
            raise NotFoundError(f"Document '{path.name}' was not found.")
        size = path.stat().st_size
        if size == 0:
            raise DocumentError(f"'{path.name}' is empty.")
        if size > self.max_file_bytes:
            raise DocumentError(f"'{path.name}' is too large "
                                f"({size / 1e6:.1f} MB; limit {self.max_file_bytes / 1e6:.0f} MB).")
        try:
            data = path.read_bytes()
        except OSError as e:
            raise DocumentError(f"'{path.name}' could not be read: {e.strerror or 'I/O error'}.") from e
        file_type = path.suffix.lower().lstrip(".")
        if file_type == "pdf" and not data.lstrip()[:1024].startswith(b"%PDF"):
            raise DocumentError(f"'{path.name}' is not a valid PDF (missing PDF header).")
        return RawDocument(path.name, file_type, data, hashlib.sha256(data).hexdigest())

    # ---- stage 2: extract + clean + chunk --------------------------------
    def parse(self, raw: RawDocument) -> ProcessedDocument:
        if raw.file_type == "pdf":
            pages, title, warnings = self._read_pdf(raw)
        else:
            pages, title, warnings = self._read_txt(raw), "", []

        chunks: list[dict] = []
        for page_no, text in pages:
            for piece in split_text(text, self.chunk_size, self.chunk_overlap):
                chunks.append({"text": piece, "page": page_no})
        if not chunks:
            hint = " (scanned PDFs need OCR, which is not supported)" if raw.file_type == "pdf" else ""
            raise DocumentError(f"No readable text found in '{raw.filename}'{hint}.")
        if not title:
            first = next((ln for ln in chunks[0]["text"].split("\n") if ln.strip()), "")
            title = first[:_TITLE_MAX].strip()
        return ProcessedDocument(raw.filename, raw.file_type, raw.content_hash, raw.size_bytes,
                                 len(pages), title, chunks, warnings)

    def process(self, path: Path) -> ProcessedDocument:
        return self.parse(self.load(path))

    # ---- readers ----------------------------------------------------------
    def _read_txt(self, raw: RawDocument) -> list[tuple[int | None, str]]:
        data = raw.data
        if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            encodings = ("utf-16",)
        else:
            if b"\x00" in data[:8192]:
                raise DocumentError(f"'{raw.filename}' looks like a binary file, not text.")
            encodings = ("utf-8-sig", "cp1252", "latin-1")
        for enc in encodings:
            try:
                text = clean_text(data.decode(enc))
                break
            except UnicodeDecodeError:
                continue
        else:
            raise DocumentError(f"Could not decode text file '{raw.filename}'.")
        if text and readable_ratio(text) < 0.7:
            raise DocumentError(f"'{raw.filename}' does not contain readable text.")
        return [(None, text)]

    def _read_pdf(self, raw: RawDocument) -> tuple[list[tuple[int | None, str]], str, list[str]]:
        try:
            reader = PdfReader(io.BytesIO(raw.data))
            if reader.is_encrypted:
                raise DocumentError(f"'{raw.filename}' is password-protected.")
            total = len(reader.pages)
            if total == 0:
                raise DocumentError(f"'{raw.filename}' has no pages.")
            texts, warnings = [], []
            for i, page in enumerate(reader.pages, start=1):
                try:
                    texts.append(clean_text(page.extract_text() or ""))
                except Exception as e:  # one broken page must not lose the whole document
                    log.warning("%s: page %d could not be read (%s)", raw.filename, i, type(e).__name__)
                    warnings.append(f"page {i} could not be read")
                    texts.append("")
            try:
                meta_title = (reader.metadata.title or "").strip() if reader.metadata else ""
            except Exception:
                meta_title = ""
        except DocumentError:
            raise
        except Exception as e:
            raise DocumentError(f"'{raw.filename}' is not a valid or readable PDF.") from e

        texts = _strip_repeated_lines(texts)
        empty = [i for i, t in enumerate(texts, start=1) if not t.strip()]
        if empty and len(empty) < total:
            warnings.append(f"{len(empty)} of {total} pages contain no extractable text")
        joined = " ".join(texts)
        if joined.strip() and readable_ratio(joined) < 0.7:
            raise DocumentError(f"'{raw.filename}' text could not be extracted reliably (garbled fonts?).")
        return [(i, t) for i, t in enumerate(texts, start=1)], meta_title[:_TITLE_MAX], warnings
