# pdf2latex — Deterministic PDF-to-LaTeX Reconstruction for *Categories, Types, and Structures*

A deterministic, reproducible, open-source conversion pipeline that reconstructs clean, editable LaTeX source files from the original PDF of:

> **Categories, Types, and Structures: An Introduction to Category Theory for the Working Computer Scientist**  
> Andrea Asperti and Giuseppe Longo (MIT Press, 1991)

This is a **document-specific reverse-engineering pipeline** built directly around the internal structure of the 1991/2003 PDF (authored in Classic Mac OS Microsoft Word 5.1 Fr and distilled via Acrobat Distiller 5.0). No LLMs, AI APIs, or remote conversion services are used at build time.

---

## Copyright & Distribution Notice

This repository distributes **original conversion software only**. It does **not** contain or redistribute the source PDF, extracted book text, reconstructed LaTeX chapters, rendered pages, or compiled output.

- Users must supply or download the original PDF separately from:  
  `https://www.di.ens.fr/users/longo/files/CategTypesStructures/book.pdf`  
  (verified SHA-256: `24d6d859415a9c155047f10b2a3750b9cac591831e2df42ff94ec43c5e58baf0`).
- `inputs/` and `build/` are ignored by Git and must never be committed.
- The MIT license in [LICENSE](LICENSE) applies solely to the software in this repository and does not grant permission to redistribute the source book or any generated output. See [NOTICE](NOTICE).

---

## Requirements

- **Python**: `>= 3.11` (developed and pinned on CPython 3.12 via [requirements.lock](requirements.lock))
- **TeX distribution**: TeX Live with `pdflatex` and standard packages (`amsmath`, `amssymb`, `amsthm`, `mathtools`, `tikz`, `tikz-cd`, `booktabs`, `enumitem`, `geometry`, `fancyhdr`, `hyperref`, `cleveref`). If `mathpartir` is installed it is used automatically; otherwise a built-in semantic `\inferrule` macro is provided in the generated preamble.

---

## Quickstart

```bash
# 1. Create a virtual environment and install pinned dependencies
python3 -m venv .venv
.venv/bin/pip install -r requirements.lock
.venv/bin/pip install -e . --no-deps

# 2. Download the original PDF to inputs/book.pdf (gitignored)
make fetch

# 3. Inspect PDF metadata, fonts, vector paths, and raster images
make inspect

# 4. Run full deterministic LaTeX reconstruction, 2-pass pdflatex compilation, and coverage validation
make validate

# 5. Run the 20-page structural benchmark
make benchmark

# 6. Verify byte-for-byte determinism across two clean rebuilds
make determinism

# 7. Run synthetic unit & end-to-end tests (requires no copyrighted PDF)
make test
```

### Make Targets

| Target | Description |
|---|---|
| `make fetch` | Download the original PDF into `inputs/book.pdf` and print its SHA-256 checksum |
| `make inspect` | Run forensic PDF inspection and save JSON summary to `build/inspect/report.json` |
| `make extract` | Dump normalized geometric `PageIR` JSON files to `build/ir/` |
| `make latex` | Reconstruct the complete multi-file LaTeX project in `build/latex/` |
| `make pdf` | Build LaTeX sources and compile `build/latex/main.pdf` via `pdflatex` (`SOURCE_DATE_EPOCH=0`) |
| `make validate` | Full build, 2-pass compilation, glyph accounting, math/structure checks, and coverage reports |
| `make benchmark` | Verify all 20 representative benchmark pages defined in `profiles/categories-types-structures/benchmark.yaml` |
| `make determinism` | Run full reconstruction twice into clean directories and verify byte-identical outputs |
| `make test` | Run `pytest` on unit tests and synthetic ReportLab PDF fixtures |
| `make clean` | Remove all generated files under `build/` |

---

## Generated LaTeX Project Layout

Running `make latex` or `make validate` produces a standard, editable LaTeX book project in `build/latex/` (gitignored):

```text
build/latex/
├── main.tex
├── preamble.tex
├── macros.tex
├── frontmatter/
│   ├── titlepage.tex
│   └── introduction.tex
├── chapters/
│   └── ch01.tex ... ch12.tex
├── diagrams/
│   └── fallback_p*.pdf       # deterministic local vector fallbacks for 1-bit raster diagrams
└── bibliography.tex
```

Machine-readable and human-readable validation reports are written to `build/reports/coverage.json` and `build/reports/coverage.md`.

---

## Command-Line Interface

```bash
# Full build with strict exit-code checking (nonzero exit on unresolved/pending glyphs or syntax issues)
.venv/bin/python -m pdf2latex build inputs/book.pdf --out build/latex --clean --strict

# Reconstruct specific pages or a single chapter (1..12)
.venv/bin/python -m pdf2latex build inputs/book.pdf --pages 75,79,85,89,91 --out build/sample
.venv/bin/python -m pdf2latex build inputs/book.pdf --chapter 4 --out build/ch04

# Dump normalized geometric PageIR JSON for selected pages
.venv/bin/python -m pdf2latex extract inputs/book.pdf --pages 75 --out build/ir

# Compile generated LaTeX deterministically (SOURCE_DATE_EPOCH=0)
.venv/bin/python -m pdf2latex compile build/latex/main.tex

# Render layout bounding-box diagnostic overlay PNG for local inspection
.venv/bin/python -m pdf2latex viz-page inputs/book.pdf --page 75 --out build/viz

# Verify byte-for-byte determinism across two clean output directories
.venv/bin/python -m pdf2latex check-determinism inputs/book.pdf
```

---

## Pipeline Architecture

```text
Original PDF (inputs/book.pdf)
    │
    ▼
extract/      PyMuPDF rawdict glyph (origin baseline), vector path, and raster image extraction
    │
    ▼
fonts/        Complete deterministic mapper for all 11 fonts (Symbol, MacRoman, WinAnsi, Helvetica, Apple PUA)
    │
    ▼
geometry/     Underline binding, vector arrow/overbrace/rule classification, visual line & script clustering
    │
    ▼
layout/       Running header/footer filtering, 2-column inference rules, tables, headings, theorem/proof/bib blocks
    │
    ▼
mathematics/  Structured AST (Sequence, Symbol, Identifier, Script, Underline, Overbrace, InferenceRule) -> LaTeX
    │
    ▼
diagrams/     Geometric vector diagram graph parser (tikz-cd) + deterministic raster-to-vector PDF fallbacks
    │
    ▼
document/     Front matter, Parts I–II, Chapters 1–12, cross-page paragraph merging, \label/\ref, bibliography
    │
    ▼
emit/         Deterministic multi-file LaTeX emitter (LF line endings, zero timestamps or host paths)
    │
    ▼
validate/     100% glyph disposition accounting, syntax/structure checks, 2-pass pdflatex, determinism & benchmark
```

### Repository Structure

```text
.
├── Makefile
├── pyproject.toml
├── requirements.lock
├── LICENSE / NOTICE
├── docs/
│   ├── technical_report.md   # Forensic analysis of the source PDF
│   └── progress_log.md       # Engineering decisions and measured results
├── profiles/
│   └── categories-types-structures/
│       ├── profile.yaml      # Typography & layout parameters
│       ├── corrections.yaml  # Source-derived geometric & structural rules
│       └── benchmark.yaml    # 20 representative benchmark page expectations
├── src/pdf2latex/            # Staged reconstruction pipeline
├── tests/                    # Unit tests & synthetic ReportLab PDF fixtures
└── tools/                    # Standalone forensic inspection scripts
```

---

## Measured Validation Baseline

Verified against `inputs/book.pdf` (SHA-256 `24d6d859...8baf0`):

| Check | Measured Result |
|---|---|
| Source pages processed | `300 / 300` |
| Source glyph disposition accounting | `590,443 / 590,443` accounted (`545,316` emitted, `2,997` combined, `42,130` intentionally excluded; **`0` pending, `0` unresolved**) |
| Document structure | Front matter, Parts I–II, `12` chapters, `62` sections, `410` theorem-like environments, `116` proofs, `165` bibliography entries, `108` inference rules, `2` multi-column tables |
| Semantic vector diagrams (`tikz-cd`) | `11 / 11` reconstructed |
| Raster diagram local vector fallbacks | `130 / 130` emitted and reported separately (not counted as semantic reconstructions) |
| Representative benchmark | `20 / 20` pages passed |
| LaTeX compilation (2-pass `pdflatex`) | Exit `0`, `253` pages, `0` errors, `0` missing characters, `0` undefined references |
| Byte-for-byte determinism | `identical=True` across all `148` generated `.tex` and `.pdf` fallback files |
| Synthetic test suite (`pytest`) | `6 / 6` passed |

## Known Limitations

- **130 embedded 1-bit raster diagrams (81 pages)**: In the 1991 Word 5.1 source PDF, these figures are 72-dpi monochrome bitmaps containing no PDF text glyphs or vector paths. Rather than performing unverified OCR or inventing mathematical content, the pipeline traces each bitmap deterministically into a crisp local vector PDF fallback (`build/latex/diagrams/fallback_*.pdf`), annotates each insertion with `% DIAGRAM FALLBACK`, and reports every fallback separately from semantic `tikz-cd` reconstructions.
- **Dense inline notation edge cases**: Certain dense inline expressions (such as BNF grammars or single-letter variables inside prose) may occasionally segment inline math spans slightly differently from hand-authored LaTeX while preserving source content.

See [docs/technical_report.md](docs/technical_report.md) and [docs/progress_log.md](docs/progress_log.md) for full technical details.
