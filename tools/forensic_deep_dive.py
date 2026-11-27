#!/usr/bin/env python3
"""Deep forensic analysis of fonts, Symbol encodings, images, vector drawings, and extractors."""

from __future__ import annotations

import collections
import io
from pathlib import Path

import fontTools.ttLib as ttLib
import pdfplumber
import pikepdf
import pymupdf


def inspect_fonts_deep(pdf_path: Path) -> None:
    print("=== 1. DEEP FONT & ENCODING ANALYSIS (pikepdf + fontTools) ===")
    with pikepdf.open(pdf_path) as pdf:
        seen = set()
        for pno, page in enumerate(pdf.pages, start=1):
            res = page.get("/Resources")
            if not res or "/Font" not in res:
                continue
            for rname, fobj in res["/Font"].items():
                og = fobj.objgen
                if og in seen:
                    continue
                seen.add(og)
                bf = str(fobj.get("/BaseFont", ""))
                st = str(fobj.get("/Subtype", ""))
                enc = fobj.get("/Encoding")
                print(f"\nFont {og} res={rname} BaseFont={bf} Subtype={st} Encoding={enc}")
                if "/ToUnicode" in fobj:
                    tu = bytes(fobj["/ToUnicode"].read_bytes()).decode("latin1", errors="replace")
                    print(f"  ToUnicode CMap ({len(tu)} bytes):")
                    for line in tu.splitlines():
                        if line.strip():
                            print("   ", line)
                if st == "/Type0" and "/DescendantFonts" in fobj:
                    df = fobj["/DescendantFonts"][0]
                    print(f"  DescendantFont: BaseFont={df.get('/BaseFont')} Subtype={df.get('/Subtype')}")
                    fd = df.get("/FontDescriptor")
                    if fd:
                        for k in ("/FontFile", "/FontFile2", "/FontFile3"):
                            if k in fd:
                                data = bytes(fd[k].read_bytes())
                                print(f"  Embedded {k}: {len(data)} bytes")
                                try:
                                    tt = ttLib.TTFont(io.BytesIO(data))
                                    print(f"    GlyphOrder ({len(tt.getGlyphOrder())}): {tt.getGlyphOrder()[:40]}")
                                    cmap = tt.getBestCmap()
                                    if cmap:
                                        print(f"    Best cmap entries: {len(cmap)}, sample: {list(cmap.items())[:15]}")
                                except Exception as e:
                                    print(f"    fontTools error: {e}")
                elif "/FontDescriptor" in fobj:
                    fd = fobj["/FontDescriptor"]
                    for k in ("/FontFile", "/FontFile2", "/FontFile3"):
                        if k in fd:
                            data = bytes(fd[k].read_bytes())
                            print(f"  Embedded {k}: {len(data)} bytes")
                            if k == "/FontFile2":
                                try:
                                    tt = ttLib.TTFont(io.BytesIO(data))
                                    gorder = tt.getGlyphOrder()
                                    print(f"    GlyphOrder ({len(gorder)}): {gorder[:30]}")
                                    for tbl in tt["cmap"].tables:
                                        print(f"    cmap platform={tbl.platformID} platEnc={tbl.platEncID} entries={len(tbl.cmap)}")
                                        if "Symbol" in bf or "MacRoman" in str(enc):
                                            sample = [(hex(k), v) for k, v in sorted(tbl.cmap.items())[:25]]
                                            print(f"      sample: {sample}")
                                except Exception as e:
                                    print(f"    fontTools error: {e}")


def inspect_symbol_comparison(pdf_path: Path) -> None:
    print("\n=== 2. EXTRACTOR COMPARISON ON SYMBOL & MACROMAN FONTS ===")
    # Find all unique (raw_font, char_code, pymupdf_char) using raw content stream vs pymupdf vs pdfplumber
    doc = pymupdf.open(pdf_path)
    pymupdf_chars_by_font: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for pno in range(len(doc)):
        raw = doc[pno].get_text("rawdict")
        for b in raw.get("blocks", []):
            if b.get("type") != 0:
                continue
            for line in b.get("lines", []):
                for s in line.get("spans", []):
                    fn = s["font"]
                    for ch in s.get("chars", []):
                        pymupdf_chars_by_font[fn][ch["c"]] += 1

    print("\nPyMuPDF unique chars in Symbol font (top 80):")
    for ch, cnt in pymupdf_chars_by_font["Symbol"].most_common(80):
        print(f"  U+{ord(ch):04X} ({repr(ch):8s}): {cnt}")

    print("\nPyMuPDF non-ASCII chars in Times-Roman / Times-Italic / Times-Bold:")
    for fn in ("Times-Roman", "Times-Italic", "Times-Bold", "Times-BoldItalic", "Helvetica", "Helvetica-Bold", "Courier"):
        non_ascii = [(ch, cnt) for ch, cnt in pymupdf_chars_by_font[fn].most_common() if ch and ord(ch) > 127]
        if non_ascii:
            print(f"  {fn}: " + ", ".join(f"U+{ord(c):04X}({repr(c)}):{n}" for c, n in non_ascii[:35]))

    # Compare pdfplumber on page 21 and page 75
    with pdfplumber.open(pdf_path) as pdf:
        for pno in [14, 21, 75]:
            p = pdf.pages[pno - 1]
            sym_chars = collections.Counter()
            for c in p.chars:
                if "Symbol" in c.get("fontname", ""):
                    sym_chars[(c["fontname"], c["text"], hex(ord(c["text"][0])) if c["text"] else "")] += 1
            print(f"\npdfplumber Symbol chars on page {pno}:")
            for k, v in sym_chars.most_common(30):
                print(f"  {k}: {v}")
    doc.close()


def inspect_images_and_drawings(pdf_path: Path) -> None:
    print("\n=== 3. IMAGES & VECTOR DRAWINGS ANALYSIS ===")
    doc = pymupdf.open(pdf_path)
    img_pages = []
    img_sizes = collections.Counter()
    for idx in range(len(doc)):
        page = doc[idx]
        pno = idx + 1
        imgs = page.get_images(full=True)
        if imgs:
            rects = []
            for info in imgs:
                xref = info[0]
                w, h, bpc, cs = info[2], info[3], info[4], info[5]
                img_sizes[(w, h, bpc, cs)] += 1
                for r in page.get_image_rects(xref):
                    rects.append((round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1), w, h))
            img_pages.append((pno, len(imgs), rects))
    print(f"Total pages with images: {len(img_pages)}")
    for pno, n, rects in img_pages:
        print(f"  Page {pno:3d}: {n} img(s) -> {rects[:4]}")

    print("\nVector drawing primitives breakdown across entire book:")
    op_counts = collections.Counter()
    line_orient = collections.Counter()
    curve_count = 0
    rect_count = 0
    fill_only = 0
    stroke_only = 0
    both_fs = 0
    for idx in range(len(doc)):
        for d in doc[idx].get_drawings():
            has_f = d.get("fill") is not None
            has_s = d.get("color") is not None
            if has_f and has_s:
                both_fs += 1
            elif has_f:
                fill_only += 1
            elif has_s:
                stroke_only += 1
            for item in d.get("items", []):
                op = item[0]
                op_counts[op] += 1
                if op == "l":
                    p1, p2 = item[1], item[2]
                    dx, dy = abs(p2.x - p1.x), abs(p2.y - p1.y)
                    if dy < 1.0 and dx >= 1.0:
                        line_orient["horizontal"] += 1
                    elif dx < 1.0 and dy >= 1.0:
                        line_orient["vertical"] += 1
                    else:
                        line_orient["diagonal"] += 1
                elif op == "c":
                    curve_count += 1
                elif op == "re":
                    rect_count += 1
    print(f"  Drawing ops: {dict(op_counts)}")
    print(f"  Lines: {dict(line_orient)}, curves={curve_count}, rects={rect_count}")
    print(f"  Paint modes: fill_only={fill_only}, stroke_only={stroke_only}, both={both_fs}")

    # Sample drawings on page 75 and page 163
    for pno in [75, 163, 243]:
        page = doc[pno - 1]
        ds = page.get_drawings()
        print(f"\n  Sample drawings on page {pno} (total {len(ds)}):")
        for d in ds[:12]:
            r = d["rect"]
            ops = [it[0] for it in d["items"]]
            print(f"    rect=({r.x0:.1f},{r.y0:.1f},{r.x1:.1f},{r.y1:.1f}) fill={d.get('fill')} stroke={d.get('color')} w={d.get('width')} ops={ops[:8]}")
    doc.close()


def inspect_raw_content_stream(pdf_path: Path, page_num: int) -> None:
    print(f"\n=== 4. RAW CONTENT STREAM SAMPLE (Page {page_num}) ===")
    with pikepdf.open(pdf_path) as pdf:
        page = pdf.pages[page_num - 1]
        raw = bytes(page.Contents.read_bytes()).decode("latin1", errors="replace")
        lines = raw.splitlines()
        print(f"Total content stream lines: {len(lines)}, bytes: {len(raw)}")
        for line in lines[:70]:
            print(" ", line)


if __name__ == "__main__":
    p = Path("inputs/book.pdf")
    inspect_fonts_deep(p)
    inspect_symbol_comparison(p)
    inspect_images_and_drawings(p)
    inspect_raw_content_stream(p, 21)
