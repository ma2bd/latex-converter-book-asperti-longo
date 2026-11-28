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
- **TeX distribution**: TeX Live with `pdflatex`, `bibtex`, `makeindex`, and standard packages (`amsmath`, `amssymb`, `amsthm`, `mathtools`, `tikz`, `tikz-cd`, `booktabs`, `enumitem`, `geometry`, `fancyhdr`, `makeidx`, `natbib`, `xcolor`, `hyperref`, `cleveref`, `microtype`). Optional packages (`newtxtext`/`newtxmath`, `mathpartir`) are enabled automatically via `\IfFileExists` with clean built-in fallbacks (`lmodern`, semantic `\inferrule` / `mathpar`).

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
│   └── fallback_p239_i01.pdf # deterministic local vector fallback for textless non-commutative figure
└── bibliography.bib          # genuine BibTeX database (or bibliography.tex in --style faithful mode)
```

### Output Styles (`--style idiomatic` vs `--style faithful`)

By default (`--style idiomatic`), the emitter produces modern, publication-grade LaTeX:
- **Standard `amsthm` environments** (`definition`, `proposition`, `lemma`, `theorem`, `corollary`, `example`, `remark`, `exercise`) with automatic hierarchical numbering and `cleveref` (`\cref`/`\Cref`) cross-references.
- **Title Case headings** (preserving math spans and acronyms such as `CCC`, `PER`, `PL`).
- **Semantic macros & environments**: `\cat{C}`, `\id`, `\dom`, `\cod`, `\Ob`, `\Mor`, `\eval`, `\fst`, `\snd`, `\cur`, `\app`, `\colon` morphism typing, `\bigcup`/`\bigcap`, `align*` multi-line derivations, `mathpar` inference rules, `\ie`/`\eg`, and `\defined{...}\index{...}` generating a back-of-book **Subject Index** via `makeindex`.
- **Genuine BibTeX (`bibliography.bib`)** compiled via `bibtex` (`natbib` `plainnat`) with clickable in-text `\citet{...}` links.
- **Modern typography**: `microtype`, `newtxtext`/`newtxmath` (fallback `lmodern`), and subtle `MidnightBlue` hyperlinks.

Pass `--style faithful` to preserve the original 1991 typography (`bookformal` fixed numbering, ALL-CAPS chapter headings, raw `thebibliography`).

### Verified Manuscript Errata (`--apply-errata` / `--no-apply-errata`)

By default (`--apply-errata`, used by all `Makefile` targets), verified mathematical and cross-reference errata from the original 1991 manuscript are applied deterministically (strictly scoped by chapter and source PDF page) and highlighted in red via the `\erratum{...}` macro (`ErrataRed` in `macros.tex`). The cover page (`frontmatter/titlepage.tex`) also includes a red notice stating that the experimental LaTeX-formatted version was generated by post-processing the original 1991 PDF manuscript, is not meant to be distributed, and highlights corrections to suspected errata in red.

Pass `--no-apply-errata` (or `make validate ERRATA_FLAG=--no-apply-errata`) to reproduce the unamended 1991 text verbatim.

Machine-readable and human-readable validation reports are written to `build/reports/coverage.json` and `build/reports/coverage.md`.

---

## Command-Line Interface

```bash
# Full build (idiomatic LaTeX + red-highlighted errata default) with strict exit-code checking
.venv/bin/python -m pdf2latex build inputs/book.pdf --out build/latex --clean --strict

# Build without applying original-manuscript errata
.venv/bin/python -m pdf2latex build inputs/book.pdf --no-apply-errata --out build/latex_unamended --clean --strict

# Faithful 1991-style build (preserving exact original numbering and ALL-CAPS chapter headings)
.venv/bin/python -m pdf2latex build inputs/book.pdf --style faithful --no-apply-errata --out build/latex_faithful --clean --strict

# Reconstruct specific pages or a single chapter (1..12)
.venv/bin/python -m pdf2latex build inputs/book.pdf --pages 75,79,85,89,91 --out build/sample
.venv/bin/python -m pdf2latex build inputs/book.pdf --chapter 4 --out build/ch04

# Dump normalized geometric PageIR JSON for selected pages
.venv/bin/python -m pdf2latex extract inputs/book.pdf --pages 75 --out build/ir

# Compile generated LaTeX deterministically (pdflatex -> bibtex -> makeindex -> 2x pdflatex, SOURCE_DATE_EPOCH=0)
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
│   └── technical_report.md   # Forensic analysis of the source PDF & pipeline architecture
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
| Source glyph disposition accounting | `590,443 / 590,443` accounted (`545,828` emitted, `3,710` combined, `40,905` intentionally excluded; **`0` pending, `0` unresolved**) |
| Document structure | Front matter, Parts I–II, `12` chapters, `62` sections, `429` theorem-like environments (`amsthm`), `116` proofs, `165` BibTeX entries (`77` `\citet` links), `215` indexed defined terms (`makeindex`), `99` inference rules (`80` `mathpar`), `2` multi-column tables |
| Semantic idiomatic upgrades | `252` `\cref`/`\Cref` links, `2,143` `\cat{...}`, `421` `\id`, `1,286` `\colon`, `247` `align*` derivations |
| Semantic vector diagrams (`tikz-cd`) | `11 / 11` reconstructed |
| Semantic 1-bit raster diagrams (`tikz-cd`) | `129 / 130` reconstructed deterministically from QuickDraw 72-dpi bitmaps |
| Diagram local vector fallbacks | `1 / 130` (textless 3-line fan on source p. 239; reported separately) |
| Representative benchmark | `20 / 20` pages passed |
| LaTeX compilation (`pdflatex` + `bibtex` + `makeindex`) | Exit `0`, `239` pages, `0` errors, `0` missing characters, `0` undefined references (both `--style idiomatic` and `--style faithful`) |
| Byte-for-byte determinism | `identical=True` across all `19` generated files |
| Synthetic & unit test suite (`pytest`) | `14 / 14` passed |

## Known Limitations

- **1 non-commutative raster figure (source p. 239)**: A textless 3-line fan figure with no labeled nodes or arrows is emitted as a deterministic local vector PDF fallback (`diagrams/fallback_p239_i01.pdf`) and reported separately from semantic `tikz-cd` reconstructions.
- **Dense raster diagrams & inline notation edge cases**: A few very dense 72-dpi multi-arrow diagrams (e.g., complex cone/colimit diagrams with overlapping labels) or dense inline expressions may benefit from targeted geometric refinements while remaining editable `tikz-cd` / LaTeX source.

See [docs/technical_report.md](docs/technical_report.md) for the full forensic analysis of the source PDF and pipeline architecture.
