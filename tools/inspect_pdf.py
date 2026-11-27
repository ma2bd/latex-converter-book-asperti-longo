#!/usr/bin/env python3
"""Deep forensic inspection of the source PDF using PyMuPDF, pikepdf, pdfplumber, and pdfminer."""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
from pathlib import Path
from typing import Any

import fitz
import pikepdf


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_pikepdf_fonts(pdf_path: Path) -> dict[str, Any]:
    """Inspect raw PDF font dictionaries via pikepdf."""
    fonts_by_key: dict[str, dict[str, Any]] = {}
    type3_pages: list[int] = []
    form_xobjects = 0
    image_xobjects = 0
    pdf_version = ""
    info_dict: dict[str, str] = {}

    with pikepdf.open(pdf_path) as pdf:
        pdf_version = str(pdf.pdf_version)
        if pdf.docinfo:
            for k, v in pdf.docinfo.items():
                info_dict[str(k)] = str(v)

        seen_font_objids: set[tuple[int, int]] = set()
        for page_idx, page in enumerate(pdf.pages, start=1):
            resources = page.get("/Resources")
            if not resources:
                continue
            # Check XObjects
            xobjs = resources.get("/XObject")
            if xobjs:
                for _name, xobj in xobjs.items():
                    try:
                        subtype = str(xobj.get("/Subtype", ""))
                        if subtype == "/Image":
                            image_xobjects += 1
                        elif subtype == "/Form":
                            form_xobjects += 1
                    except Exception:
                        pass

            # Check Fonts
            font_dict = resources.get("/Font")
            if not font_dict:
                continue
            for res_name, font_ref in font_dict.items():
                try:
                    font = font_ref
                    objgen = font.objgen if hasattr(font, "objgen") else (0, 0)
                    subtype = str(font.get("/Subtype", ""))
                    basefont = str(font.get("/BaseFont", ""))
                    if subtype == "/Type3":
                        type3_pages.append(page_idx)
                    key = f"{basefont}|{subtype}|{objgen}"
                    if objgen != (0, 0) and objgen in seen_font_objids:
                        if key in fonts_by_key:
                            fonts_by_key[key]["pages"].append(page_idx)
                        continue
                    seen_font_objids.add(objgen)

                    enc = font.get("/Encoding")
                    enc_summary: Any = None
                    diff_count = 0
                    diff_sample: list[str] = []
                    if enc is None:
                        enc_summary = None
                    elif isinstance(enc, pikepdf.Name):
                        enc_summary = str(enc)
                    else:
                        base_enc = str(enc.get("/BaseEncoding", ""))
                        diffs = enc.get("/Differences")
                        if diffs is not None:
                            diff_list = [str(x) for x in diffs]
                            diff_count = len(diff_list)
                            diff_sample = diff_list[:20]
                        enc_summary = {
                            "BaseEncoding": base_enc,
                            "DifferencesCount": diff_count,
                            "DifferencesSample": diff_sample,
                        }

                    has_tounicode = "/ToUnicode" in font
                    first_char = int(font.get("/FirstChar", -1)) if "/FirstChar" in font else None
                    last_char = int(font.get("/LastChar", -1)) if "/LastChar" in font else None
                    has_widths = "/Widths" in font
                    has_charprocs = "/CharProcs" in font
                    charprocs_count = len(font["/CharProcs"]) if has_charprocs else 0

                    fd = font.get("/FontDescriptor")
                    embedded = None
                    if fd is not None:
                        for ff_key in ("/FontFile", "/FontFile2", "/FontFile3"):
                            if ff_key in fd:
                                embedded = ff_key
                                break

                    fonts_by_key[key] = {
                        "res_name": str(res_name),
                        "basefont": basefont,
                        "subtype": subtype,
                        "objgen": list(objgen),
                        "encoding": enc_summary,
                        "has_tounicode": has_tounicode,
                        "first_char": first_char,
                        "last_char": last_char,
                        "has_widths": has_widths,
                        "charprocs_count": charprocs_count,
                        "embedded": embedded,
                        "pages": [page_idx],
                    }
                except Exception as exc:
                    fonts_by_key[f"ERR|{page_idx}|{res_name}"] = {"error": str(exc)}

    return {
        "pdf_version": pdf_version,
        "docinfo": info_dict,
        "font_object_count": len(fonts_by_key),
        "type3_page_count": len(set(type3_pages)),
        "form_xobject_refs": form_xobjects,
        "image_xobject_refs": image_xobjects,
        "fonts": list(fonts_by_key.values()),
    }


def inspect_pymupdf(pdf_path: Path) -> dict[str, Any]:
    """Inspect document structure, drawings, images, fonts, and page profiles via PyMuPDF."""
    doc = fitz.open(pdf_path)
    page_sizes = collections.Counter()
    font_span_counts = collections.Counter()
    font_size_counts = collections.Counter()
    font_flags_counts = collections.Counter()
    total_chars = 0
    total_drawings = 0
    total_images = 0
    pages_with_drawings: list[tuple[int, int]] = []
    pages_with_images: list[tuple[int, int]] = []
    headings_candidates: list[dict[str, Any]] = []
    pua_chars = collections.Counter()
    replacement_chars = 0

    for idx in range(len(doc)):
        page = doc[idx]
        pno = idx + 1
        rect = page.rect
        page_sizes[(round(rect.width, 1), round(rect.height, 1))] += 1

        drawings = page.get_drawings()
        if drawings:
            total_drawings += len(drawings)
            pages_with_drawings.append((pno, len(drawings)))

        images = page.get_images(full=True)
        if images:
            total_images += len(images)
            pages_with_images.append((pno, len(images)))

        raw = page.get_text("rawdict")
        for block in raw.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                line_text_parts = []
                max_sz = 0.0
                fonts_in_line = set()
                for span in line.get("spans", []):
                    fname = span.get("font", "")
                    fsize = round(span.get("size", 0.0), 1)
                    fflags = span.get("flags", 0)
                    chars = span.get("chars", [])
                    font_span_counts[fname] += len(chars)
                    font_size_counts[(fname, fsize)] += len(chars)
                    font_flags_counts[(fname, fflags)] += len(chars)
                    total_chars += len(chars)
                    max_sz = max(max_sz, fsize)
                    fonts_in_line.add(fname)
                    for ch in chars:
                        c = ch.get("c", "")
                        line_text_parts.append(c)
                        if c == "\ufffd":
                            replacement_chars += 1
                        elif c and 0xE000 <= ord(c[0]) <= 0xF8FF:
                            pua_chars[(fname, hex(ord(c[0])))] += 1
                line_text = "".join(line_text_parts).strip()
                if max_sz >= 13.0 and line_text and len(line_text) < 120:
                    headings_candidates.append(
                        {
                            "page": pno,
                            "size": max_sz,
                            "fonts": sorted(fonts_in_line),
                            "y0": round(line["bbox"][1], 1),
                            "text": line_text,
                        }
                    )

    toc = doc.get_toc()
    meta = doc.metadata
    page_count = len(doc)
    doc.close()

    # Sort pages by drawing count descending
    top_drawing_pages = sorted(pages_with_drawings, key=lambda x: (-x[1], x[0]))[:40]

    return {
        "page_count": page_count,
        "metadata": meta,
        "toc_count": len(toc),
        "toc_sample": toc[:30],
        "page_sizes": {f"{w}x{h}": c for (w, h), c in page_sizes.items()},
        "total_chars": total_chars,
        "replacement_chars": replacement_chars,
        "pua_chars_top": [{"font": k[0], "code": k[1], "count": v} for k, v in pua_chars.most_common(30)],
        "font_char_counts": font_span_counts.most_common(),
        "font_size_top": [
            {"font": f, "size": s, "chars": c} for (f, s), c in font_size_counts.most_common(50)
        ],
        "total_drawings": total_drawings,
        "pages_with_drawings_count": len(pages_with_drawings),
        "top_drawing_pages": top_drawing_pages,
        "total_images": total_images,
        "pages_with_images": pages_with_images[:30],
        "heading_candidates_count": len(headings_candidates),
        "heading_candidates_sample": headings_candidates[:80],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect PDF internals.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    pdf_path: Path = args.pdf
    report = {
        "file": str(pdf_path),
        "size_bytes": pdf_path.stat().st_size,
        "sha256": sha256_file(pdf_path),
        "pikepdf": inspect_pikepdf_fonts(pdf_path),
        "pymupdf": inspect_pymupdf(pdf_path),
    }

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2, ensure_ascii=False))

    # Print concise summary to stdout (without copyrighted text dumps)
    print(f"File: {pdf_path} ({report['size_bytes']} bytes)")
    print(f"SHA-256: {report['sha256']}")
    print(f"PDF version: {report['pikepdf']['pdf_version']}")
    print(f"Pages: {report['pymupdf']['page_count']}")
    print(f"Page sizes: {report['pymupdf']['page_sizes']}")
    print(f"Metadata (pikepdf): {report['pikepdf']['docinfo']}")
    print(f"Metadata (pymupdf): {report['pymupdf']['metadata']}")
    print(f"TOC entries: {report['pymupdf']['toc_count']}")
    print(f"Total chars: {report['pymupdf']['total_chars']}")
    print(f"Replacement chars (U+FFFD): {report['pymupdf']['replacement_chars']}")
    print(f"Total vector drawings: {report['pymupdf']['total_drawings']} across {report['pymupdf']['pages_with_drawings_count']} pages")
    print(f"Total images: {report['pymupdf']['total_images']} across {len(report['pymupdf']['pages_with_images'])} pages")
    print(f"Type3 pages: {report['pikepdf']['type3_page_count']}, Form XObjects: {report['pikepdf']['form_xobject_refs']}, Image XObjects: {report['pikepdf']['image_xobject_refs']}")
    print(f"Distinct pikepdf font objects: {report['pikepdf']['font_object_count']}")
    print("\n--- Font families (by basefont/subtype) ---")
    by_base = collections.defaultdict(list)
    for f in report["pikepdf"]["fonts"]:
        if "error" in f:
            continue
        by_base[(f["basefont"], f["subtype"], f["embedded"], f["has_tounicode"])].append(f)
    for (bf, st, emb, tu), items in sorted(by_base.items(), key=lambda kv: -sum(len(i["pages"]) for i in kv[1])):
        pages = sorted({p for i in items for p in i["pages"]})
        enc = items[0]["encoding"]
        enc_str = enc if isinstance(enc, str) or enc is None else f"{enc.get('BaseEncoding')}+diff({enc.get('DifferencesCount')})"
        print(f"  {bf:30s} {st:10s} emb={str(emb):10s} ToUnicode={str(tu):5s} enc={enc_str:30s} objs={len(items):3d} pages={len(pages):3d}")
    print("\n--- Top PyMuPDF font char counts ---")
    for fname, cnt in report["pymupdf"]["font_char_counts"][:35]:
        print(f"  {fname:35s} {cnt:8d}")
    print("\n--- Top drawing pages (page, drawing_count) ---")
    print(" ", report["pymupdf"]["top_drawing_pages"][:25])
    if report["pymupdf"]["pages_with_images"]:
        print("\n--- Pages with images ---")
        print(" ", report["pymupdf"]["pages_with_images"][:20])
    if report["pymupdf"]["pua_chars_top"]:
        print("\n--- Top PUA chars ---")
        for item in report["pymupdf"]["pua_chars_top"][:15]:
            print(" ", item)


if __name__ == "__main__":
    main()
