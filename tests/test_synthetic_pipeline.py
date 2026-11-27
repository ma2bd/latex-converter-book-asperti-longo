"""End-to-end tests on synthetic ReportLab PDFs: extraction, layout, math, diagrams, compilation, and determinism."""

from __future__ import annotations

from pathlib import Path

from pdf2latex.cli import run_pipeline
from pdf2latex.extract import extract_document
from pdf2latex.layout import analyze_page_layout
from pdf2latex.model import Disposition
from pdf2latex.profile import load_profile
from pdf2latex.validate import check_determinism, compile_latex, validate_book


def test_synthetic_pdf_end_to_end_and_determinism(synthetic_math_pdf: Path, tmp_path: Path) -> None:
    out_a = tmp_path / "out_a"
    out_b = tmp_path / "out_b"

    book_a = run_pipeline(synthetic_math_pdf, out_a, clean=True)
    run_pipeline(synthetic_math_pdf, out_b, clean=True)

    # 1. Byte-for-byte determinism
    det = check_determinism(out_a, out_b)
    assert det["identical"] is True, f"Determinism diffs: {det['diffs']}"
    assert det["files_compared"] >= 4

    # 2. Full glyph disposition accounting (zero pending, zero unresolved)
    report = validate_book(book_a, tex_dir=out_a)
    assert report.pages_processed == 2
    assert report.pending_glyphs_count == 0
    assert len(report.unresolved_glyphs) == 0
    assert len(report.math_issues) == 0

    # 3. Structural & mathematical checks on generated chapter (default idiomatic style)
    ch1_tex = (out_a / "chapters" / "ch01.tex").read_text(encoding="utf-8")
    assert r"\chapter{Synthetic Categories}" in ch1_tex
    assert r"\section{Basic Objects and Morphisms}" in ch1_tex
    assert r"\begin{definition}" in ch1_tex
    assert r"\begin{proof}" in ch1_tex
    assert r"\underline{" in ch1_tex
    assert r"\begin{mathpar}" in ch1_tex
    assert r"\inferrule" in ch1_tex
    assert r"\vdash" in ch1_tex
    assert r"_{a}" in ch1_tex
    assert r"^{2}" in ch1_tex
    assert r"\begin{tikzcd}" in ch1_tex

    # 4. Vector commutative square reconstructed with 4 nodes and 4 edges
    assert report.vector_diagrams_reconstructed == 1

    # 5. Generated LaTeX compiles cleanly with pdflatex
    comp = compile_latex(out_a / "main.tex", passes=2)
    assert comp.success is True, f"Compile errors: {comp.errors}"
    assert comp.compiled_pages >= 1
    assert len(comp.errors) == 0
    assert len(comp.missing_chars) == 0


def test_synthetic_pdf_faithful_style(synthetic_math_pdf: Path, tmp_path: Path) -> None:
    out_f = tmp_path / "out_faithful"
    book_f = run_pipeline(synthetic_math_pdf, out_f, clean=True, style="faithful")
    report = validate_book(book_f, tex_dir=out_f)
    assert report.pending_glyphs_count == 0
    assert len(report.math_issues) == 0

    ch1_tex = (out_f / "chapters" / "ch01.tex").read_text(encoding="utf-8")
    assert r"\chapter{SYNTHETIC CATEGORIES}" in ch1_tex
    assert r"\begin{bookformal}{Definition}{1.1.1}" in ch1_tex

    comp = compile_latex(out_f / "main.tex", passes=2)
    assert comp.success is True, f"Faithful compile errors: {comp.errors}"
    assert len(comp.errors) == 0


def test_header_footer_provenance_and_exclusion(synthetic_math_pdf: Path) -> None:
    profile = load_profile()
    irs = extract_document(synthetic_math_pdf)
    pl = analyze_page_layout(irs[0], profile)
    assert pl.page_ir.printed_page_label == "1"
    excluded_reasons = {
        g.disposition_reason for g in pl.page_ir.glyphs if g.disposition == Disposition.EXCLUDED
    }
    assert "running_footer" in excluded_reasons
    assert all(g.disposition != Disposition.PENDING for g in pl.page_ir.glyphs)
