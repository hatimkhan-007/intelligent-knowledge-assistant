"""Build small but valid text PDFs without any PDF library (used by tests and demos)."""


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(pages: list[list[str]], header: str = "", footer: bool = False) -> bytes:
    """`pages` is a list of pages, each a list of text lines. Optional repeating header/footer."""
    objs: list[bytes | None] = []

    def add(b):
        objs.append(b)
        return len(objs)

    catalog, pages_obj = add(None), add(None)
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    kids = []
    for number, lines in enumerate(pages, 1):
        ops = []
        if header:
            ops.append(f"BT /F1 11 Tf 72 790 Td ({_esc(header)}) Tj ET")
        y = 740
        for line in lines:
            ops.append(f"BT /F1 12 Tf 72 {y} Td ({_esc(line)}) Tj ET")
            y -= 20
        if footer:
            ops.append(f"BT /F1 9 Tf 72 40 Td (Page {number} of {len(pages)}) Tj ET")
        stream = "\n".join(ops).encode("latin-1")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        kids.append(add(
            f"<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 {font} 0 R >> >> /Contents {content} 0 R >>".encode()))
    objs[catalog - 1] = f"<< /Type /Catalog /Pages {pages_obj} 0 R >>".encode()
    objs[pages_obj - 1] = (f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] "
                           f"/Count {len(kids)} >>").encode()
    pdf, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objs, 1):
        offsets.append(len(pdf))
        pdf += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        pdf += f"{off:010d} 00000 n \n".encode()
    pdf += (f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return bytes(pdf)
