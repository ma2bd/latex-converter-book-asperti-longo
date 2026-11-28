"""Command-line interface for deterministic PDF-to-LaTeX reconstruction."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import pymupdf

from pdf2latex.document import AssembledBook, assemble_document
from pdf2latex.emit import emit_latex_project
from pdf2latex.extract import extract_document, sha256_file
from pdf2latex.layout import analyze_page_layout
from pdf2latex.profile import DEFAULT_PROFILE_DIR, load_profile
from pdf2latex.validate import (
    check_determinism,
    compile_latex,
    render_visual_diagnostic,
    run_benchmark,
    validate_book,
    write_coverage_reports,
)

# Deterministic PDF page ranges for each chapter (verified against source PDF)
CHAPTER_PAGE_RANGES: dict[int, tuple[int, int]] = {
    1: (8, 16),
    2: (17, 46),
    3: (47, 69),
    4: (70, 94),
    5: (95, 126),
    6: (127, 138),
    7: (139, 172),
    8: (173, 210),
    9: (211, 247),
    10: (248, 257),
    11: (258, 278),
    12: (279, 289),
}


def parse_page_spec(spec: str | None, chapter: int | None) -> list[int] | None:
    if chapter is not None:
        if chapter not in CHAPTER_PAGE_RANGES:
            raise SystemExit(f"Unknown chapter {chapter}; expected 1..12")
        lo, hi = CHAPTER_PAGE_RANGES[chapter]
        return list(range(lo, hi + 1))
    if not spec:
        return None
    pages: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            pages.update(range(int(a), int(b) + 1))
        else:
            pages.add(int(part))
    return sorted(pages)


def run_pipeline(
    pdf_path: Path,
    out_dir: Path,
    pages: list[int] | None = None,
    profile_dir: Path | None = None,
    clean: bool = False,
    style: str = "idiomatic",
    apply_errata: bool = True,
) -> AssembledBook:
    if clean and out_dir.exists():
        shutil.rmtree(out_dir)
    profile = load_profile(profile_dir)
    page_irs = extract_document(pdf_path, pages=pages)
    doc = pymupdf.open(pdf_path)
    try:
        page_layouts = [analyze_page_layout(ir, profile, pdf_doc=doc) for ir in page_irs]
    finally:
        doc.close()
    book = assemble_document(page_layouts, profile, style=style, apply_errata=apply_errata)
    emit_latex_project(book, pdf_path, out_dir)
    return book


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pdf2latex",
        description="Deterministic PDF-to-LaTeX pipeline for Categories, Types, and Structures (Asperti & Longo, 1991).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # extract
    p_ext = sub.add_parser("extract", help="Extract normalized geometric PageIR JSON dumps.")
    p_ext.add_argument("pdf", type=Path)
    p_ext.add_argument("--out", type=Path, default=Path("build/ir"))
    p_ext.add_argument("--pages", type=str, default=None)
    p_ext.add_argument("--chapter", type=int, default=None)

    # build
    p_bld = sub.add_parser("build", help="Run full deterministic reconstruction to LaTeX.")
    p_bld.add_argument("pdf", type=Path)
    p_bld.add_argument("--out", type=Path, default=Path("build/latex"))
    p_bld.add_argument("--report-dir", type=Path, default=Path("build/reports"))
    p_bld.add_argument("--pages", type=str, default=None)
    p_bld.add_argument("--chapter", type=int, default=None)
    p_bld.add_argument("--style", choices=["idiomatic", "faithful"], default="idiomatic")
    p_bld.add_argument(
        "--apply-errata",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Apply verified 1991 manuscript errata highlighted in red (default: enabled).",
    )
    p_bld.add_argument("--clean", action="store_true")
    p_bld.add_argument("--strict", action="store_true")

    # compile
    p_cmp = sub.add_parser("compile", help="Compile generated LaTeX project with pdflatex.")
    p_cmp.add_argument("main_tex", type=Path)
    p_cmp.add_argument("--passes", type=int, default=2)

    # validate
    p_val = sub.add_parser("validate", help="Build, compile, and run full validation & coverage reports.")
    p_val.add_argument("pdf", type=Path)
    p_val.add_argument("--out", type=Path, default=Path("build/latex"))
    p_val.add_argument("--report-dir", type=Path, default=Path("build/reports"))
    p_val.add_argument("--pages", type=str, default=None)
    p_val.add_argument("--chapter", type=int, default=None)
    p_val.add_argument("--style", choices=["idiomatic", "faithful"], default="idiomatic")
    p_val.add_argument(
        "--apply-errata",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Apply verified 1991 manuscript errata highlighted in red (default: enabled).",
    )
    p_val.add_argument("--strict", action="store_true")

    # benchmark
    p_bmk = sub.add_parser("benchmark", help="Run representative benchmark pages and check expectations.")
    p_bmk.add_argument("pdf", type=Path)
    p_bmk.add_argument(
        "--profile",
        type=Path,
        default=DEFAULT_PROFILE_DIR / "benchmark.yaml",
    )
    p_bmk.add_argument("--out", type=Path, default=Path("build/benchmark"))
    p_bmk.add_argument("--style", choices=["idiomatic", "faithful"], default="idiomatic")
    p_bmk.add_argument(
        "--apply-errata",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Apply verified 1991 manuscript errata highlighted in red (default: enabled).",
    )

    # check-determinism
    p_det = sub.add_parser("check-determinism", help="Run pipeline twice into clean dirs and verify byte-identical outputs.")
    p_det.add_argument("pdf", type=Path)
    p_det.add_argument("--out-a", type=Path, default=Path("build/det_a"))
    p_det.add_argument("--out-b", type=Path, default=Path("build/det_b"))
    p_det.add_argument("--pages", type=str, default=None)
    p_det.add_argument("--style", choices=["idiomatic", "faithful"], default="idiomatic")
    p_det.add_argument(
        "--apply-errata",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Apply verified 1991 manuscript errata highlighted in red (default: enabled).",
    )

    # viz-page
    p_viz = sub.add_parser("viz-page", help="Render layout bounding-box diagnostic overlay for a page.")
    p_viz.add_argument("pdf", type=Path)
    p_viz.add_argument("--page", type=int, required=True)
    p_viz.add_argument("--out", type=Path, default=Path("build/viz"))

    args = parser.parse_args(argv)

    if args.command == "extract":
        pages = parse_page_spec(args.pages, args.chapter)
        irs = extract_document(args.pdf, pages=pages)
        args.out.mkdir(parents=True, exist_ok=True)
        for ir in irs:
            (args.out / f"page_{ir.page:03d}.json").write_text(
                json.dumps(ir.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
        print(f"Extracted {len(irs)} page IR files to {args.out} (PDF SHA-256: {sha256_file(args.pdf)[:16]}...)")
        return 0

    if args.command == "build":
        pages = parse_page_spec(args.pages, args.chapter)
        book = run_pipeline(
            args.pdf,
            args.out,
            pages=pages,
            clean=args.clean,
            style=args.style,
            apply_errata=args.apply_errata,
        )
        report = validate_book(book, tex_dir=args.out)
        json_p, md_p = write_coverage_reports(report, args.report_dir)
        print(
            f"Built LaTeX in {args.out}: pages={report.pages_processed}, "
            f"glyphs={report.total_glyphs}, pending={report.pending_glyphs_count}, "
            f"unresolved={len(report.unresolved_glyphs)}, "
            f"vec_diagrams={report.vector_diagrams_reconstructed}, "
            f"raster_tikzcd={report.raster_diagrams_reconstructed}, "
            f"fallbacks={report.diagram_fallbacks}, "
            f"inf_rules={report.inference_rules_reconstructed}, "
            f"errata={len(book.errata_applied)}, "
            f"math_issues={len(report.math_issues)}"
        )
        print(f"Reports: {json_p}, {md_p}")
        if args.strict and (len(report.unresolved_glyphs) > 0 or report.pending_glyphs_count > 0 or len(report.math_issues) > 0):
            return 2
        return 0

    if args.command == "compile":
        res = compile_latex(args.main_tex, passes=args.passes)
        print(
            f"Compile success={res.success} rc={res.returncode} pages={res.compiled_pages} "
            f"errors={len(res.errors)} missing_chars={len(res.missing_chars)} "
            f"undef_refs={len(res.undefined_refs)} warnings={res.warnings_count}"
        )
        for e in res.errors[:10]:
            print("  ERROR:", e)
        return 0 if res.success else 1

    if args.command == "validate":
        pages = parse_page_spec(args.pages, args.chapter)
        book = run_pipeline(
            args.pdf,
            args.out,
            pages=pages,
            clean=True,
            style=args.style,
            apply_errata=args.apply_errata,
        )
        comp = compile_latex(args.out / "main.tex", passes=2)
        report = validate_book(book, tex_dir=args.out, compilation=comp)
        json_p, md_p = write_coverage_reports(report, args.report_dir)
        print(
            f"Validated: compile_ok={comp.success} ({comp.compiled_pages}p), "
            f"glyphs={report.total_glyphs}, pending={report.pending_glyphs_count}, "
            f"unresolved={len(report.unresolved_glyphs)}, math_issues={len(report.math_issues)}, "
            f"vec_diagrams={report.vector_diagrams_reconstructed}, "
            f"raster_tikzcd={report.raster_diagrams_reconstructed}, fallbacks={report.diagram_fallbacks}, "
            f"errata={len(book.errata_applied)}"
        )
        print(f"Reports: {json_p}, {md_p}")
        if args.strict and (
            not comp.success
            or len(report.unresolved_glyphs) > 0
            or report.pending_glyphs_count > 0
            or len(report.math_issues) > 0
        ):
            return 2
        return 0 if comp.success else 1

    if args.command == "benchmark":
        import yaml

        spec = yaml.safe_load(args.profile.read_text(encoding="utf-8"))
        b_pages = [int(e["pdf_page"]) for e in spec.get("benchmark_pages", [])]
        book = run_pipeline(
            args.pdf,
            args.out,
            pages=b_pages,
            clean=True,
            style=args.style,
            apply_errata=args.apply_errata,
        )
        res = run_benchmark(book, args.profile)
        print(f"Benchmark: {res['passed']}/{res['total']} pages passed.")
        for p in res["pages"]:
            if not p["passed"]:
                failed_checks = [c for c in p["checks"] if not c["ok"]]
                print(f"  FAIL p.{p['pdf_page']} ({p['role']}): {failed_checks}")
        return 0 if res["failed"] == 0 else 1

    if args.command == "check-determinism":
        pages = parse_page_spec(args.pages, None)
        run_pipeline(
            args.pdf,
            args.out_a,
            pages=pages,
            clean=True,
            style=args.style,
            apply_errata=args.apply_errata,
        )
        run_pipeline(
            args.pdf,
            args.out_b,
            pages=pages,
            clean=True,
            style=args.style,
            apply_errata=args.apply_errata,
        )
        res = check_determinism(args.out_a, args.out_b)
        print(f"Determinism: identical={res['identical']}, files_compared={res['files_compared']}")
        for d in res["diffs"][:20]:
            print("  DIFF:", d)
        return 0 if res["identical"] else 1

    if args.command == "viz-page":
        profile = load_profile()
        irs = extract_document(args.pdf, pages=[args.page])
        pl = analyze_page_layout(irs[0], profile)
        out_png = render_visual_diagnostic(args.pdf, pl, args.out / f"viz_p{args.page:03d}.png")
        print(f"Wrote diagnostic overlay to {out_png}")
        return 0

    return 0
