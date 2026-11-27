"""Deterministic glyph, vector path, and raster image extraction using PyMuPDF."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable

import pymupdf

from pdf2latex.model import BBox, Glyph, PageIR, RasterImage, VectorPath


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _extract_path_points(items: list) -> tuple[list[str], list[tuple[float, float]]]:
    ops: list[str] = []
    pts: list[tuple[float, float]] = []
    for item in items:
        op = item[0]
        ops.append(op)
        if op == "l":
            p1, p2 = item[1], item[2]
            pts.append((round(float(p1.x), 2), round(float(p1.y), 2)))
            pts.append((round(float(p2.x), 2), round(float(p2.y), 2)))
        elif op == "c":
            for p in item[1:5]:
                pts.append((round(float(p.x), 2), round(float(p.y), 2)))
        elif op == "re":
            r = item[1]
            pts.append((round(float(r.x0), 2), round(float(r.y0), 2)))
            pts.append((round(float(r.x1), 2), round(float(r.y1), 2)))
        elif op == "qu":
            q = item[1]
            for p in (q.ul, q.ur, q.lr, q.ll):
                pts.append((round(float(p.x), 2), round(float(p.y), 2)))
    return ops, pts


def extract_page(doc: pymupdf.Document, page_number: int) -> PageIR:
    """Extract normalized glyphs, vector paths, and raster images for 1-based page_number."""
    page = doc[page_number - 1]
    rect = page.rect
    ir = PageIR(
        page=page_number,
        width=round(float(rect.width), 2),
        height=round(float(rect.height), 2),
    )

    # 1. Extract glyphs via rawdict for exact per-character origin (baseline) and bbox
    raw = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_MEDIABOX_CLIP)
    glyph_idx = 0
    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                font = str(span.get("font", ""))
                size = round(float(span.get("size", 0.0)), 2)
                flags = int(span.get("flags", 0))
                color = int(span.get("color", 0))
                for ch in span.get("chars", []):
                    c = ch.get("c", "")
                    if not c:
                        continue
                    origin = ch.get("origin", (0.0, 0.0))
                    bbox = BBox.from_seq(ch.get("bbox", (0.0, 0.0, 0.0, 0.0)))
                    glyph_idx += 1
                    ir.glyphs.append(
                        Glyph(
                            glyph_id=f"p{page_number:03d}_g{glyph_idx:05d}",
                            page=page_number,
                            char=c,
                            codepoint=ord(c[0]),
                            font=font,
                            size=size,
                            flags=flags,
                            bbox=bbox,
                            origin_x=round(float(origin[0]), 2),
                            baseline_y=round(float(origin[1]), 2),
                            color=color,
                            render_order=glyph_idx,
                        )
                    )

    # 2. Extract vector drawings deterministically
    drawings = page.get_drawings()
    for p_idx, d in enumerate(drawings, start=1):
        r = d.get("rect")
        if r is None:
            continue
        ops, pts = _extract_path_points(d.get("items", []))
        stroke = d.get("color")
        fill = d.get("fill")
        width = d.get("width")
        ir.paths.append(
            VectorPath(
                path_id=f"p{page_number:03d}_v{p_idx:04d}",
                page=page_number,
                bbox=BBox.from_seq((r.x0, r.y0, r.x1, r.y1)),
                ops=ops,
                points=pts,
                stroke_color=tuple(round(float(x), 3) for x in stroke) if stroke else None,
                fill_color=tuple(round(float(x), 3) for x in fill) if fill else None,
                stroke_width=round(float(width), 3) if width is not None else None,
                seqno=int(d.get("seqno", p_idx)),
            )
        )

    # 3. Extract raster images deterministically ordered by (y0, x0, xref)
    img_records: list[tuple[float, float, int, int, int, BBox]] = []
    seen_rects: set[tuple[int, float, float, float, float]] = set()
    for info in page.get_images(full=True):
        xref = int(info[0])
        pw, ph = int(info[2]), int(info[3])
        for r in page.get_image_rects(xref):
            bb = BBox.from_seq((r.x0, r.y0, r.x1, r.y1))
            key = (xref, bb.x0, bb.y0, bb.x1, bb.y1)
            if key in seen_rects:
                continue
            seen_rects.add(key)
            img_records.append((bb.y0, bb.x0, xref, pw, ph, bb))
    img_records.sort(key=lambda t: (t[0], t[1], t[2]))
    for i_idx, (_y0, _x0, xref, pw, ph, bb) in enumerate(img_records, start=1):
        ir.images.append(
            RasterImage(
                image_id=f"p{page_number:03d}_i{i_idx:02d}",
                page=page_number,
                xref=xref,
                bbox=bb,
                pixel_width=pw,
                pixel_height=ph,
            )
        )

    return ir


def extract_document(
    pdf_path: Path, pages: Iterable[int] | None = None
) -> list[PageIR]:
    """Extract normalized PageIR objects for all or selected 1-based pages."""
    doc = pymupdf.open(pdf_path)
    try:
        total = len(doc)
        if pages is None:
            page_nums = list(range(1, total + 1))
        else:
            page_nums = sorted({p for p in pages if 1 <= p <= total})
        return [extract_page(doc, pno) for pno in page_nums]
    finally:
        doc.close()
