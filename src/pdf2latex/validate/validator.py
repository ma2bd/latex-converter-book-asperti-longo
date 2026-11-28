"""Independent validation suite: glyph disposition accounting, structure, math checks, compilation, and determinism."""

from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf
import yaml

from pdf2latex.document import AssembledBook
from pdf2latex.model import Disposition


@dataclass
class CompilationResult:
    success: bool
    returncode: int
    pdf_path: Path | None
    errors: list[str] = field(default_factory=list)
    missing_chars: list[str] = field(default_factory=list)
    undefined_refs: list[str] = field(default_factory=list)
    warnings_count: int = 0
    compiled_pages: int = 0


@dataclass
class ValidationReport:
    pages_processed: int
    total_glyphs: int
    disposition_counts: dict[str, int]
    exclusion_reasons: dict[str, int]
    unresolved_glyphs: list[dict[str, Any]]
    pending_glyphs_count: int
    chapters_found: list[int]
    total_sections: int
    total_theorems: int
    total_proofs: int
    bib_entries_count: int
    vector_diagrams_reconstructed: int
    raster_diagrams_reconstructed: int
    diagram_fallbacks: int
    inference_rules_reconstructed: int
    tables_reconstructed: int
    math_issues: list[dict[str, Any]]
    compilation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "pages_processed": self.pages_processed,
            "total_glyphs": self.total_glyphs,
            "disposition_counts": self.disposition_counts,
            "exclusion_reasons": self.exclusion_reasons,
            "unresolved_glyphs_count": len(self.unresolved_glyphs),
            "unresolved_glyphs_sample": self.unresolved_glyphs[:30],
            "pending_glyphs_count": self.pending_glyphs_count,
            "chapters_found": self.chapters_found,
            "total_sections": self.total_sections,
            "total_theorems": self.total_theorems,
            "total_proofs": self.total_proofs,
            "bib_entries_count": self.bib_entries_count,
            "vector_diagrams_reconstructed": self.vector_diagrams_reconstructed,
            "raster_diagrams_reconstructed": self.raster_diagrams_reconstructed,
            "diagram_fallbacks": self.diagram_fallbacks,
            "inference_rules_reconstructed": self.inference_rules_reconstructed,
            "tables_reconstructed": self.tables_reconstructed,
            "math_issues_count": len(self.math_issues),
            "math_issues_sample": self.math_issues[:30],
            "compilation": self.compilation,
        }


def _check_math_balance(tex_dir: Path) -> list[dict[str, Any]]:
    """Inspect generated .tex files for unbalanced braces, dollars, or environments."""
    issues: list[dict[str, Any]] = []
    for tex_path in sorted(tex_dir.rglob("*.tex")):
        if tex_path.name in ("preamble.tex", "macros.tex"):
            continue
        text = tex_path.read_text(encoding="utf-8")
        rel = str(tex_path.relative_to(tex_dir))
        env_stack: list[tuple[str, int]] = []
        for lineno, raw_line in enumerate(text.splitlines(), start=1):
            # Strip comments (unescaped %)
            line = re.sub(r"(?<!\\)%.*$", "", raw_line)
            if not line.strip():
                continue
            # Check odd count of unescaped `$` on a single line (outside tikzcd/verbatim)
            dollars = len(re.findall(r"(?<!\\)\$", line))
            if dollars % 2 != 0:
                issues.append(
                    {"file": rel, "line": lineno, "kind": "unbalanced_dollar", "snippet": line[:80]}
                )
            # Check brace balance on each line (except lines opening/closing multiline macros)
            opens = len(re.findall(r"(?<!\\)\{", line))
            closes = len(re.findall(r"(?<!\\)\}", line))
            if opens != closes:
                issues.append(
                    {"file": rel, "line": lineno, "kind": "unbalanced_braces", "snippet": line[:80]}
                )
            for m in re.finditer(r"\\(begin|end)\{([^}]+)\}", line):
                kind_env, name = m.group(1), m.group(2)
                if kind_env == "begin":
                    env_stack.append((name, lineno))
                else:
                    if not env_stack or env_stack[-1][0] != name:
                        issues.append(
                            {
                                "file": rel,
                                "line": lineno,
                                "kind": "mismatched_env",
                                "snippet": f"\\end{{{name}}} vs stack {env_stack[-1] if env_stack else None}",
                            }
                        )
                    else:
                        env_stack.pop()
        for name, lineno in env_stack:
            issues.append(
                {"file": rel, "line": lineno, "kind": "unclosed_env", "snippet": f"\\begin{{{name}}}"}
            )
    return issues


def validate_book(
    book: AssembledBook,
    tex_dir: Path | None = None,
    compilation: CompilationResult | None = None,
) -> ValidationReport:
    """Compute independent glyph coverage, structural, and math validation metrics."""
    disp_counts: collections.Counter[str] = collections.Counter()
    excl_reasons: collections.Counter[str] = collections.Counter()
    unresolved: list[dict[str, Any]] = []
    pending_cnt = 0
    total_glyphs = 0

    for pl in book.all_page_layouts:
        for g in pl.page_ir.glyphs:
            total_glyphs += 1
            disp_counts[g.disposition.value] += 1
            if g.disposition == Disposition.EXCLUDED:
                excl_reasons[g.disposition_reason or "unspecified"] += 1
            elif g.disposition == Disposition.UNRESOLVED:
                unresolved.append(
                    {
                        "page": g.page,
                        "glyph_id": g.glyph_id,
                        "font": g.font,
                        "codepoint": hex(g.codepoint),
                        "bbox": g.bbox.to_dict(),
                        "reason": g.disposition_reason,
                    }
                )
            elif g.disposition == Disposition.PENDING:
                pending_cnt += 1

    math_issues = _check_math_balance(tex_dir) if tex_dir and tex_dir.exists() else []

    comp_dict = None
    if compilation is not None:
        comp_dict = {
            "success": compilation.success,
            "returncode": compilation.returncode,
            "compiled_pages": compilation.compiled_pages,
            "errors_count": len(compilation.errors),
            "errors_sample": compilation.errors[:20],
            "missing_chars_count": len(compilation.missing_chars),
            "missing_chars_sample": compilation.missing_chars[:20],
            "undefined_refs_count": len(compilation.undefined_refs),
            "undefined_refs_sample": compilation.undefined_refs[:20],
            "warnings_count": compilation.warnings_count,
        }

    return ValidationReport(
        pages_processed=len(book.all_page_layouts),
        total_glyphs=total_glyphs,
        disposition_counts=dict(sorted(disp_counts.items())),
        exclusion_reasons=dict(sorted(excl_reasons.items())),
        unresolved_glyphs=unresolved,
        pending_glyphs_count=pending_cnt,
        chapters_found=[c.number for c in book.chapters],
        total_sections=sum(len(c.sections) for c in book.chapters),
        total_theorems=sum(c.theorem_count for c in book.chapters),
        total_proofs=sum(c.proof_count for c in book.chapters),
        bib_entries_count=len(book.bib_entries),
        vector_diagrams_reconstructed=sum(c.vector_diagram_count for c in book.chapters),
        raster_diagrams_reconstructed=sum(c.raster_diagram_count for c in book.chapters),
        diagram_fallbacks=sum(c.fallback_diagram_count for c in book.chapters),
        inference_rules_reconstructed=sum(c.inference_rule_count for c in book.chapters),
        tables_reconstructed=sum(c.table_count for c in book.chapters),
        math_issues=math_issues,
        compilation=comp_dict,
    )


def compile_latex(main_tex: Path, passes: int = 2) -> CompilationResult:
    """Compile generated main.tex deterministically using pdflatex (+ bibtex & makeindex when present)."""
    env = os.environ.copy()
    env["SOURCE_DATE_EPOCH"] = "0"
    env["FORCE_SOURCE_DATE"] = "1"
    if "/Library/TeX/texbin" not in env.get("PATH", ""):
        env["PATH"] = f"/Library/TeX/texbin:{env.get('PATH', '')}"

    pdf_cmd = [
        "pdflatex",
        "-interaction=nonstopmode",
        "-halt-on-error",
        main_tex.name,
    ]
    stem = main_tex.stem
    work_dir = main_tex.parent

    # Pass 1: pdflatex
    proc = subprocess.run(pdf_cmd, cwd=work_dir, env=env, capture_output=True, text=True, check=False)
    last_rc = proc.returncode

    if last_rc == 0:
        # Step 2: Run bibtex if bibliography.bib exists and .aux references \bibdata
        aux_path = work_dir / f"{stem}.aux"
        bib_path = work_dir / "bibliography.bib"
        ran_bib = False
        if bib_path.exists() and aux_path.exists() and r"\bibdata" in aux_path.read_text(encoding="latin1", errors="replace"):
            subprocess.run(["bibtex", stem], cwd=work_dir, env=env, capture_output=True, text=True, check=False)
            ran_bib = True

        # Step 3: Run pdflatex after bibtex so citations, \cref, and TOC widths stabilize BEFORE indexing!
        stabilize_passes = max(passes - 1, 2 if ran_bib else 1)
        for _ in range(stabilize_passes):
            proc = subprocess.run(pdf_cmd, cwd=work_dir, env=env, capture_output=True, text=True, check=False)
            last_rc = proc.returncode
            if last_rc != 0:
                break

        # Step 4: Run makeindex on the stabilized .idx, then re-run pdflatex until .idx reaches a fixed point
        idx_path = work_dir / f"{stem}.idx"
        if last_rc == 0 and idx_path.exists() and idx_path.stat().st_size > 0:
            for _ in range(2):
                idx_before = idx_path.read_bytes()
                subprocess.run(["makeindex", idx_path.name], cwd=work_dir, env=env, capture_output=True, text=True, check=False)
                proc = subprocess.run(pdf_cmd, cwd=work_dir, env=env, capture_output=True, text=True, check=False)
                last_rc = proc.returncode
                if last_rc != 0:
                    break
                if idx_path.exists() and idx_path.read_bytes() == idx_before:
                    break

    log_path = main_tex.with_suffix(".log")
    log_text = log_path.read_text(encoding="latin1", errors="replace") if log_path.exists() else ""

    errors: list[str] = []
    missing_chars: list[str] = []
    undefined_refs: list[str] = []
    warnings_count = 0

    for line in log_text.splitlines():
        if line.startswith("!"):
            errors.append(line.strip())
        elif "Missing character:" in line:
            missing_chars.append(line.strip())
        elif "Reference `" in line and "undefined" in line:
            undefined_refs.append(line.strip())
        elif "Warning:" in line:
            warnings_count += 1

    pdf_out = main_tex.with_suffix(".pdf")
    compiled_pages = 0
    if pdf_out.exists():
        try:
            d = pymupdf.open(pdf_out)
            compiled_pages = len(d)
            d.close()
        except Exception:
            pass

    return CompilationResult(
        success=(last_rc == 0 and pdf_out.exists() and len(errors) == 0),
        returncode=last_rc,
        pdf_path=pdf_out if pdf_out.exists() else None,
        errors=errors,
        missing_chars=missing_chars,
        undefined_refs=undefined_refs,
        warnings_count=warnings_count,
        compiled_pages=compiled_pages,
    )


def write_coverage_reports(report: ValidationReport, report_dir: Path) -> tuple[Path, Path]:
    """Write machine-readable coverage.json and human-readable coverage.md."""
    report_dir.mkdir(parents=True, exist_ok=True)
    json_path = report_dir / "coverage.json"
    md_path = report_dir / "coverage.md"

    data = report.to_dict()
    json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    accounted = (
        report.disposition_counts.get("emitted", 0)
        + report.disposition_counts.get("combined", 0)
        + report.disposition_counts.get("excluded", 0)
    )
    lines = [
        "# Reconstruction Coverage & Validation Report",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Pages processed | {report.pages_processed} |",
        f"| Total source glyphs | {report.total_glyphs} |",
        f"| Accounted glyphs (emitted + combined + excluded) | {accounted} |",
        f"| Pending (unaccounted) glyphs | {report.pending_glyphs_count} |",
        f"| Unresolved glyphs | {len(report.unresolved_glyphs)} |",
        f"| Chapters found | {len(report.chapters_found)} ({report.chapters_found}) |",
        f"| Sections found | {report.total_sections} |",
        f"| Theorem-like environments | {report.total_theorems} |",
        f"| Proofs | {report.total_proofs} |",
        f"| Bibliography entries | {report.bib_entries_count} |",
        f"| Semantic vector diagrams reconstructed (`tikz-cd`) | {report.vector_diagrams_reconstructed} |",
        f"| Semantic 1-bit raster diagrams reconstructed (`tikz-cd`) | {report.raster_diagrams_reconstructed} |",
        f"| Diagram local vector fallbacks (reported separately) | {report.diagram_fallbacks} |",
        f"| Inference rules reconstructed | {report.inference_rules_reconstructed} |",
        f"| Tables reconstructed | {report.tables_reconstructed} |",
        f"| LaTeX/math syntax issues | {len(report.math_issues)} |",
        "",
        "## Source Glyph Dispositions",
        "",
        "| Disposition | Count |",
        "|---|---|",
    ]
    for k, v in sorted(report.disposition_counts.items()):
        lines.append(f"| `{k}` | {v} |")
    lines.extend(["", "## Intentional Exclusion Breakdown", "", "| Reason | Count |", "|---|---|"])
    for k, v in sorted(report.exclusion_reasons.items()):
        lines.append(f"| `{k}` | {v} |")

    if report.compilation is not None:
        c = report.compilation
        lines.extend(
            [
                "",
                "## LaTeX Compilation",
                "",
                f"- Success: `{c['success']}` (exit code `{c['returncode']}`)",
                f"- Compiled PDF pages: `{c['compiled_pages']}`",
                f"- Errors: `{c['errors_count']}`",
                f"- Missing characters: `{c['missing_chars_count']}`",
                f"- Undefined references: `{c['undefined_refs_count']}`",
                f"- Warnings: `{c['warnings_count']}`",
            ]
        )

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def run_benchmark(
    book: AssembledBook,
    benchmark_yaml: Path,
) -> dict[str, Any]:
    """Verify structural and reconstruction expectations on the representative benchmark pages."""
    spec = yaml.safe_load(benchmark_yaml.read_text(encoding="utf-8"))
    by_page = {pl.page_ir.page: pl for pl in book.all_page_layouts}
    results: list[dict[str, Any]] = []
    passed = 0
    failed = 0

    for entry in spec.get("benchmark_pages", []):
        pno = int(entry["pdf_page"])
        role = str(entry["role"])
        exp = entry.get("expectations", {})
        pl = by_page.get(pno)
        checks: list[tuple[str, bool, str]] = []
        if pl is None:
            checks.append(("page_present", False, f"Page {pno} missing"))
        else:
            all_tex = "\n".join(b.latex for b in pl.blocks)
            kinds = collections.Counter(b.kind for b in pl.blocks)
            if "vector_diagram_count" in exp:
                got = len(pl.vector_diagrams)
                want = int(exp["vector_diagram_count"])
                checks.append(("vector_diagram_count", got == want, f"got={got}, want={want}"))
            if "bitmap_diagram_count" in exp:
                got = kinds["raster_diagram"] + kinds["diagram_fallback"]
                want = int(exp["bitmap_diagram_count"])
                checks.append(("bitmap_diagram_count", got == want, f"got={got}, want={want}"))
            if "overbrace_count" in exp:
                got = len(pl.overbraces)
                want = int(exp["overbrace_count"])
                checks.append(("overbrace_count", got == want, f"got={got}, want={want}"))
            if "min_inference_rules" in exp:
                got = sum(len(b.inference_rules) for b in pl.blocks)
                want = int(exp["min_inference_rules"])
                checks.append(("min_inference_rules", got >= want, f"got={got}, min={want}"))
            if "min_tables" in exp:
                got = kinds["table"]
                want = int(exp["min_tables"])
                checks.append(("min_tables", got >= want, f"got={got}, min={want}"))
            if "min_theorem_envs" in exp:
                got = kinds["theorem_start"] + kinds["unnumbered_env"]
                want = int(exp["min_theorem_envs"])
                checks.append(("min_theorem_envs", got >= want, f"got={got}, min={want}"))
            if "min_bib_entries" in exp:
                got = kinds["bib_entry"]
                want = int(exp["min_bib_entries"])
                checks.append(("min_bib_entries", got >= want, f"got={got}, min={want}"))
            if exp.get("has_tikzcd"):
                checks.append(("has_tikzcd", r"\begin{tikzcd}" in all_tex, "tikzcd env"))
            if exp.get("has_floor_ceiling"):
                ok = (r"\lfloor" in all_tex) and (r"\lceil" in all_tex)
                checks.append(("has_floor_ceiling", ok, "floor/ceiling PUA"))
            if exp.get("has_turnstile"):
                checks.append(("has_turnstile", r"\vdash" in all_tex, r"\vdash"))
            if exp.get("has_multimap"):
                checks.append(("has_multimap", r"\multimap" in all_tex, r"\multimap"))
            if exp.get("has_lambda"):
                checks.append(("has_lambda", r"\lambda" in all_tex, r"\lambda"))
            if exp.get("has_underlines"):
                checks.append(("has_underlines", r"\underline{" in all_tex, r"\underline"))
            if exp.get("has_proof"):
                checks.append(("has_proof", kinds["proof_start"] >= 1, "proof block"))
            if exp.get("has_qed"):
                checks.append(("has_qed", any(b.has_qed for b in pl.blocks), "qed marker"))
            # Zero pending or unresolved glyphs on benchmark page!
            unacc = sum(
                1 for g in pl.page_ir.glyphs if g.disposition in (Disposition.PENDING, Disposition.UNRESOLVED)
            )
            checks.append(("zero_unaccounted_glyphs", unacc == 0, f"unaccounted={unacc}"))

        ok_all = all(c[1] for c in checks)
        if ok_all:
            passed += 1
        else:
            failed += 1
        results.append(
            {
                "pdf_page": pno,
                "role": role,
                "passed": ok_all,
                "checks": [{"name": n, "ok": ok, "detail": det} for n, ok, det in checks],
            }
        )

    return {"passed": passed, "failed": failed, "total": passed + failed, "pages": results}


def check_determinism(dir_a: Path, dir_b: Path) -> dict[str, Any]:
    """Compare every generated file in dir_a and dir_b byte-for-byte via SHA-256."""
    files_a = sorted(p.relative_to(dir_a) for p in dir_a.rglob("*") if p.is_file())
    files_b = sorted(p.relative_to(dir_b) for p in dir_b.rglob("*") if p.is_file())
    rel_a = [str(p) for p in files_a]
    rel_b = [str(p) for p in files_b]
    diffs: list[str] = []
    if rel_a != rel_b:
        diffs.append(f"File sets differ: only_a={set(rel_a) - set(rel_b)}, only_b={set(rel_b) - set(rel_a)}")
    common = sorted(set(rel_a) & set(rel_b))
    for rel in common:
        ha = hashlib.sha256((dir_a / rel).read_bytes()).hexdigest()
        hb = hashlib.sha256((dir_b / rel).read_bytes()).hexdigest()
        if ha != hb:
            diffs.append(f"Byte mismatch: {rel} ({ha[:12]} vs {hb[:12]})")
    return {
        "identical": len(diffs) == 0,
        "files_compared": len(common),
        "diffs": diffs,
    }


def render_visual_diagnostic(pdf_path: Path, page_ir_layout: Any, out_png: Path, dpi: int = 150) -> Path:
    """Render a source PDF page overlaid with glyph boxes, diagram boxes, and block boxes for local inspection."""
    doc = pymupdf.open(pdf_path)
    try:
        page = doc[page_ir_layout.page_ir.page - 1]
        shape = page.new_shape()
        for blk in page_ir_layout.blocks:
            r = pymupdf.Rect(blk.bbox.x0, blk.bbox.y0, blk.bbox.x1, blk.bbox.y1)
            color = (0.0, 0.5, 0.9) if blk.kind == "vector_diagram" else (
                (0.9, 0.4, 0.0) if blk.kind == "diagram_fallback" else (0.1, 0.7, 0.2)
            )
            shape.draw_rect(r)
            shape.finish(color=color, width=0.8)
        shape.commit()
        out_png.parent.mkdir(parents=True, exist_ok=True)
        page.get_pixmap(dpi=dpi).save(out_png)
        return out_png
    finally:
        doc.close()
