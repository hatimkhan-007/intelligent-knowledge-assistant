"""Reads PDF/TXT files and splits them into overlapping chunks (keeps page numbers for PDFs)."""
import logging
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.errors import DocumentError

log = logging.getLogger(__name__)

_BREAKS = ("\n\n", "\n", ". ", " ")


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
        start = max(end - overlap, start + 1)
    return chunks


class DocumentProcessor:
    def __init__(self, chunk_size: int, chunk_overlap: int, allowed: tuple[str, ...]):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.allowed = allowed

    def is_supported(self, name: str) -> bool:
        return Path(name).suffix.lower() in self.allowed

    def _read_txt(self, path: Path) -> list[tuple[int | None, str]]:
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "utf-16", "latin-1"):
            try:
                return [(None, raw.decode(enc))]
            except UnicodeDecodeError:
                continue
        raise DocumentError(f"Could not decode text file '{path.name}'.")

    def _read_pdf(self, path: Path) -> list[tuple[int | None, str]]:
        try:
            reader = PdfReader(str(path))
            if reader.is_encrypted:
                raise DocumentError(f"'{path.name}' is password-protected.")
            return [(i + 1, page.extract_text() or "") for i, page in enumerate(reader.pages)]
        except PyPdfError as e:
            raise DocumentError(f"'{path.name}' is not a valid PDF.") from e

    def process(self, path: Path) -> list[dict]:
        """Return a list of {"text", "page"} chunks for the file."""
        if not self.is_supported(path.name):
            raise DocumentError(f"Unsupported file type: {path.suffix or 'none'}. Use PDF or TXT.")
        pages = self._read_pdf(path) if path.suffix.lower() == ".pdf" else self._read_txt(path)

        chunks: list[dict] = []
        for page_no, text in pages:
            for piece in split_text(text, self.chunk_size, self.chunk_overlap):
                chunks.append({"text": piece, "page": page_no})
        if not chunks:
            raise DocumentError(
                f"No readable text found in '{path.name}' (scanned PDFs need OCR, which is not supported)."
            )
        return chunks
