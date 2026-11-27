"""Deterministic locally generated vector PDF fallback for 1-bit raster diagrams.

Every embedded 1-bit MacPaint/PICT diagram in the source PDF contains no PDF text glyphs
or vector paths. Rather than hallucinating or silently omitting these figures, we trace
the monochrome pixels deterministically into horizontal run-length filled rectangles inside
a clean, reproducible standalone PDF (zero timestamps, zero random IDs). Every fallback
is explicitly marked and tracked separately from semantically reconstructed tikz-cd diagrams.
"""

from __future__ import annotations

import io
import zlib
from pathlib import Path

import pymupdf
from PIL import Image

from pdf2latex.model import RasterImage


def _build_deterministic_vector_pdf(
    width_pt: float, height_pt: float, pixel_w: int, pixel_h: int, rects: list[tuple[float, float, float, float]]
) -> bytes:
    """Serialize run-length black rectangles into a minimal, deterministic PDF 1.4 file."""
    cmds = ["0 g"]
    for x, y, w, h in rects:
        cmds.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re f")
    stream_bytes = ("\n".join(cmds) + "\n").encode("ascii")
    compressed = zlib.compress(stream_bytes, level=9)

    objs: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            f"3 0 obj\n<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 {width_pt:.2f} {height_pt:.2f}] "
            f"/Contents 4 0 R >>\nendobj\n"
        ).encode("ascii"),
        (
            f"4 0 obj\n<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n"
        ).encode("ascii")
        + compressed
        + b"\nendstream\nendobj\n",
    ]

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for obj in objs:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return buf.getvalue()


def generate_bitmap_vector_fallback(
    doc: pymupdf.Document,
    image: RasterImage,
    out_dir: Path,
) -> Path:
    """Trace a 1-bit bitmap diagram deterministically into a local vector PDF fallback."""
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"fallback_{image.image_id}.pdf"

    extracted = doc.extract_image(image.xref)
    pil_img = Image.open(io.BytesIO(extracted["image"])).convert("L")
    pw, ph = pil_img.size
    pixels = pil_img.load()

    w_pt = max(1.0, image.bbox.width)
    h_pt = max(1.0, image.bbox.height)
    sx = w_pt / pw
    sy = h_pt / ph

    # Auto-detect ink polarity: in 1-bit monochrome PDF images, Decode [1 0] can invert
    # white background to 0 and black ink to 255. Diagram ink always occupies < 50% of pixels.
    dark_count = sum(1 for y in range(ph) for x in range(pw) if pixels[x, y] < 128)
    invert = dark_count > (pw * ph) // 2

    def is_ink(val: int) -> bool:
        return (val >= 128) if invert else (val < 128)

    # Horizontal run-length encoding of ink pixels, then vertical merging across rows
    row_runs: list[list[tuple[int, int]]] = []
    for y in range(ph):
        runs: list[tuple[int, int]] = []
        x = 0
        while x < pw:
            if is_ink(pixels[x, y]):
                start = x
                while x < pw and is_ink(pixels[x, y]):
                    x += 1
                runs.append((start, x))
            else:
                x += 1
        row_runs.append(runs)

    # Vertical merging of identical (x0, x1) spans across consecutive rows
    active: dict[tuple[int, int], tuple[int, int]] = {}  # (x0,x1) -> (y_start, y_end)
    merged: list[tuple[int, int, int, int]] = []
    for y, runs in enumerate(row_runs):
        cur_set = set(runs)
        for span in list(active.keys()):
            if span not in cur_set:
                ys, ye = active.pop(span)
                merged.append((span[0], ys, span[1], ye))
        for span in runs:
            if span in active:
                ys, _ye = active[span]
                active[span] = (ys, y + 1)
            else:
                active[span] = (y, y + 1)
    for span, (ys, ye) in active.items():
        merged.append((span[0], ys, span[1], ye))

    # Deterministic ordering & conversion to bottom-up PDF coordinates
    merged.sort()
    pdf_rects: list[tuple[float, float, float, float]] = []
    for x0, y0, x1, y1 in merged:
        rx = x0 * sx
        rw = (x1 - x0) * sx
        rh = (y1 - y0) * sy
        ry = h_pt - y1 * sy
        pdf_rects.append((rx, ry, rw, rh))

    pdf_bytes = _build_deterministic_vector_pdf(w_pt, h_pt, pw, ph, pdf_rects)
    out_path.write_bytes(pdf_bytes)
    image.fallback_relpath = f"diagrams/{out_path.name}"
    return out_path
