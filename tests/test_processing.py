"""Task 1: document loading, validation, cleaning, chunking, metadata, page tracking."""
import hashlib

import pytest

from app.errors import DocumentError, NotFoundError
from app.services.document_processor import (
    DocumentProcessor, clean_text, split_text,
)
from tests.pdf_builder import make_pdf

PDF_TXT = (".pdf", ".txt")


def proc(size=300, overlap=50, **kw):
    return DocumentProcessor(size, overlap, PDF_TXT, **kw)


def write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    return p


# ------------------------------------------------------------------ cleaning / chunking
def test_clean_text_normalises_noise():
    raw = "Ex-\nample  of\t\ttext\r\nwith\x00 control­ chars and ﬁnal ligature.\n\n\n\nNext"
    out = clean_text(raw)
    assert "Example of text" in out and "\x00" not in out and "­" not in out
    assert "final ligature" in out and "\n\n\n" not in out and out.endswith("Next")


def test_split_makes_progress_and_respects_size():
    chunks = split_text(("Sentence number one. " * 200).strip(), 300, 50)
    assert len(chunks) > 3 and all(len(c) <= 300 for c in chunks)


def test_chunks_overlap_and_never_start_mid_word():
    text = " ".join(f"word{i:03d}" for i in range(200))
    chunks = split_text(text, 120, 30)
    assert all(c.split()[0].startswith("word") for c in chunks)
    assert all(c.split()[-1].startswith("word") and len(c.split()[-1]) == 7 for c in chunks)
    for left, right in zip(chunks, chunks[1:]):
        assert set(left.split()) & set(right.split()), "every consecutive pair should overlap"
    assert any(len(set(l.split()) & set(r.split())) >= 3 for l, r in zip(chunks, chunks[1:]))


def test_chunk_size_and_overlap_are_configurable(tmp_path):
    f = write(tmp_path, "a.txt", "Alpha beta gamma delta. " * 100)
    small = proc(200, 20).process(f)
    large = proc(1000, 100).process(f)
    assert len(small.chunks) > len(large.chunks) > 1
    with pytest.raises(ValueError):
        DocumentProcessor(100, 100, PDF_TXT)


def test_short_text_single_chunk():
    assert split_text("hello", 100, 10) == ["hello"]
    assert split_text("   ", 100, 10) == []


# ------------------------------------------------------------------ TXT
def test_txt_metadata_hash_and_title(tmp_path):
    data = "Refund Policy\n\nRefunds take five days.".encode()
    doc = proc().process(write(tmp_path, "policy.txt", data))
    assert doc.filename == "policy.txt" and doc.file_type == "txt" and doc.page_count == 1
    assert doc.content_hash == hashlib.sha256(data).hexdigest()
    assert doc.title == "Refund Policy" and doc.size_bytes == len(data)
    assert doc.chunks[0]["page"] is None
    assert doc.metadata()["content_hash"] == doc.content_hash


def test_txt_encodings(tmp_path):
    assert "café" in proc().process(write(tmp_path, "u8.txt", "café au lait".encode("utf-8"))).chunks[0]["text"]
    assert "café" in proc().process(write(tmp_path, "w.txt", "café au lait".encode("cp1252"))).chunks[0]["text"]
    assert "café" in proc().process(write(tmp_path, "u16.txt", "café au lait".encode("utf-16"))).chunks[0]["text"]


# ------------------------------------------------------------------ PDF + page tracking
def test_pdf_page_numbers_are_tracked(tmp_path):
    pages = [[f"Page {n} unique topic{n} " + "filler words here. " * 3] for n in (1, 2, 3)]
    doc = proc(200, 20).process(write(tmp_path, "g.pdf", make_pdf(pages)))
    assert doc.file_type == "pdf" and doc.page_count == 3
    for chunk in doc.chunks:
        n = chunk["page"]
        assert f"topic{n}" in chunk["text"], "chunk text must come from the page it is labelled with"
    assert {c["page"] for c in doc.chunks} == {1, 2, 3}


def test_pdf_repeated_header_and_page_numbers_removed(tmp_path):
    pages = [[f"Unique content for section {n}."] for n in range(1, 5)]
    pdf = make_pdf(pages, header="ACME Corp Confidential", footer=True)
    doc = proc().process(write(tmp_path, "h.pdf", pdf))
    joined = " ".join(c["text"] for c in doc.chunks)
    assert "ACME" not in joined and "of 4" not in joined and "Unique content for section 3" in joined


def test_pdf_with_some_blank_pages_warns_but_loads(tmp_path):
    pdf = make_pdf([["Real content on page one."], [], ["Real content on page three."]])
    doc = proc().process(write(tmp_path, "gap.pdf", pdf))
    assert {c["page"] for c in doc.chunks} == {1, 3}
    assert any("no extractable text" in w for w in doc.warnings)


# ------------------------------------------------------------------ validation / unreadable files
def test_missing_file(tmp_path):
    with pytest.raises(NotFoundError):
        proc().process(tmp_path / "ghost.txt")


def test_unsupported_type_checked_before_existence(tmp_path):
    with pytest.raises(DocumentError, match="Unsupported"):
        proc().process(tmp_path / "a.docx")


@pytest.mark.parametrize("name,data,message", [
    ("empty.txt", b"", "is empty"),
    ("blank.txt", b"   \n\t \n", "No readable text"),
    ("blank.pdf", make_pdf([[]]), "No readable text"),
    ("fake.pdf", b"this is not a pdf at all", "not a valid PDF"),
    ("broken.pdf", b"%PDF-1.4\n garbage garbage", "not a valid or readable PDF"),
    ("binary.txt", bytes(range(256)) * 8, "binary"),
])
def test_empty_and_unreadable_files_are_rejected_clearly(tmp_path, name, data, message):
    with pytest.raises(DocumentError, match=message):
        proc().process(write(tmp_path, name, data))


def test_oversized_file_rejected(tmp_path):
    f = write(tmp_path, "big.txt", "x " * 600)
    with pytest.raises(DocumentError, match="too large"):
        proc(max_file_bytes=1000).process(f)


def test_encrypted_pdf_rejected(tmp_path):
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter
    w = PdfWriter()
    for page in PdfReader(BytesIO(make_pdf([["secret text"]]))).pages:
        w.add_page(page)
    w.encrypt("pw", algorithm="RC4-128")
    out = BytesIO()
    w.write(out)
    with pytest.raises(DocumentError, match="password-protected"):
        proc().process(write(tmp_path, "locked.pdf", out.getvalue()))
