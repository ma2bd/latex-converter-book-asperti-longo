# Progress Log

## 2026-11-27

### Phase 1: Environment & Forensic Reverse Engineering
- Created `.gitignore`, `pyproject.toml`, Python 3.12 `.venv`, and pinned `requirements.lock`.
- Downloaded `inputs/book.pdf` (1,679,752 bytes, SHA-256 `24d6d859415a9c155047f10b2a3750b9cac591831e2df42ff94ec43c5e58baf0`).
- Built `tools/inspect_pdf.py` and `tools/forensic_deep_dive.py` to inspect all 300 pages using `pymupdf`, `pikepdf`, `pdfplumber`, and `fontTools`.
- Documented complete forensic findings in `docs/technical_report.md`:
  - Authored in Classic Mac OS Microsoft Word 5.1 Fr, distilled via Acrobat Distiller 5.0 (PDF 1.3).
  - 11 font objects, 590,434 source glyphs (plus 9 vector-drawn `\oplus` symbols on page 85 -> 590,443 total), 0 `U+FFFD`, 0 Type 3 fonts, 0 footnotes.
  - Complete inventory of 104 Symbol characters and 11 non-ASCII Times characters, including MacRoman `˚` (`U+02DA`) shifted `-3pt` for `\circ`, Symbol `°` (`U+00B0`) also shifted `-3pt`, Apple PUA floor/ceiling/turnstile glyphs, and 37 stray `0x1F` control chars.
  - Classified all 631 vector drawings: ~480 underlines, 11 vector commutative diagrams (pages 75, 76, 79, 91, 237), 3 Bezier/arm overbraces (page 85), 2 long inference-rule bars (pages 89–90), and white image backing rectangles.
  - Catalogued 130 1-bit bitmap diagrams across 81 pages (traced deterministically at build time into crisp local vector PDF fallbacks and reported separately).
- Established 20-page representative structural benchmark (`profiles/categories-types-structures/benchmark.yaml`).

### Phases 2–4: Core Pipeline Implementation & Full-Book Conversion
- Implemented modular typed pipeline under `src/pdf2latex/`:
  - `extract/`: normalized coordinates, exact `rawdict` per-glyph baselines (`origin_y`), deterministic IDs.
  - `fonts/`: complete deterministic mapper for all 11 fonts with zero unmapped glyphs across 300 pages.
  - `geometry/`: underline binding, vector `\oplus` synthesis, overbrace detection, visual line & sub/superscript clustering.
  - `diagrams/`: geometric vector diagram graph parser (`tikz-cd`) + deterministic auto-polarity 1-bit raster-to-vector PDF fallback builder.
  - `mathematics/`: structured AST (`SequenceNode`, `SymbolNode`, `IdentifierNode`, `ScriptNode`, `UnderlineNode`, `OverbraceNode`, `DelimitedNode`, `InferenceRuleNode`) + mixed prose/math parser & serializer.
  - `layout/`: header/footer provenance stripping, 2-column inference rule parsing, multi-column table parsing (CAM page 226), headings, theorem/proof/list/bibliography segmentation.
  - `document/`: front matter, Parts I–II, Chapters 1–12, cross-page paragraph merging, `\label`/`\ref` resolution, bibliography assembly.
  - `emit/`: multi-file deterministic LaTeX emitter (`main.tex`, `preamble.tex`, `macros.tex`, `frontmatter/`, `chapters/ch01..ch12.tex`, `diagrams/`, `bibliography.tex`).
  - `validate/`: 100% glyph disposition accounting, syntax/structure checks, 2-pass `pdflatex` compilation (`SOURCE_DATE_EPOCH=0`), benchmark verifier, byte-for-byte determinism checker, and visual overlay diagnostics.

### Phases 5–6: Refinement, Visual Audit & Verification
- Systematic fixes verified on compiled PDF renders and full-book validation:
  1. Fixed `\inferrule` fallback macro parameter escaping (`##1`/`##2`/`##3`) and math mode for rule names.
  2. Fixed heading prefix stripping and title-page plain typography (eliminating 68 -> 0 brace/math syntax issues).
  3. Recognized Word 5.1 raised-underscore encodings for `\multimap` (`__o`) and `\vdash` (`|_`), and non-subscript `\circ` (`U+00B0`, `U+02DA`).
  4. Added auto-polarity ink detection for 1-bit raster fallbacks (fixing inverted black backgrounds on all 130 fallback figures).
  5. Tightened CAM table y-bounds (p. 226), prose-stopword display-math filtering, 2-column inference rule boundary assignment, and multi-line bibliography entry merging (165 clean entries).
  6. Added synthetic ReportLab PDF unit & end-to-end test suite (`tests/`).
- Final measured results across all 300 pages:
  - `Benchmark`: 20 / 20 pages passed.
  - `Glyph accounting`: 590,443 / 590,443 accounted (`0` pending, `0` unresolved).
  - `Structure`: 12 chapters, 62 sections, 410 theorem-like environments, 116 proofs, 165 bibliography entries, 1 table, 108 inference rules.
  - `Diagrams`: 11 / 11 vector diagrams reconstructed as editable `tikz-cd`; 130 / 130 raster diagrams emitted as crisp local vector fallbacks and reported separately.
  - `Compilation`: 2-pass `pdflatex` exits 0 (`253` compiled pages, `0` errors, `0` missing chars, `0` undefined refs).
  - `Determinism`: byte-identical LaTeX & vector fallback outputs across clean rebuilds.

### Phase 7: Raster-to-`tikz-cd` Reconstruction & Idiomatic LaTeX Upgrade
- **QuickDraw 72-dpi 1-bit raster diagram parser (`src/pdf2latex/diagrams/mac_bitmap_font.py`, `raster_parser.py`)**:
  - Deterministically reconstructed **129 / 130** embedded 1-bit monochrome bitmap diagrams into editable `tikz-cd` code (140 / 141 total diagrams across the book; only 1 textless 3-line fan on p. 239 remains as a local vector fallback).
  - Fixed raster `=` pairing (e.g., Example 3.2.2) so short parallel horizontal bars render as `=` inside arrow labels rather than spurious dashed arrows, and added adaptive `[column sep=huge]` for wide horizontal arrow labels.
- **Idiomatic LaTeX edition (`--style idiomatic` default, `--style faithful` preserved)**:
  - Native `amsthm` environments (`definition`, `proposition`, `lemma`, `theorem`, `corollary`, `example`, `remark`, `exercise`) with `cleveref` (`\cref`/`\Cref`) + `\AddToHook` `\crefalias` hooks for shared-counter accuracy (`252` smart cross-references).
  - Proper Title Case headings preserving math spans and acronyms (`CCC`, `PER`, `PL`).
  - Semantic math & prose macros (`\cat{...}` × 2,143, `\id` × 421, `\colon` × 1,286, `align*` × 247, `mathpar` × 80, `\defined{...}\index{...}` × 215 generating a compiled Subject Index via `makeindex`).
  - Structural BibTeX parser (`src/pdf2latex/document/bibtex.py`) generating `bibliography.bib` (165 entries) compiled via `bibtex` (`plainnat`) with `77` clickable in-text `\citet{...}` links.
  - Full compilation pipeline (`pdflatex` → `bibtex` → `makeindex` → 2× `pdflatex`) exits `0` (`240` pages, `0` errors, `0` missing chars, `0` undefined refs) for both `--style idiomatic` and `--style faithful`, with `identical=True` determinism across all `19` generated files and `9/9` unit & synthetic tests passing.

### Known Limitations & Open Items
- **1 non-commutative raster figure (source p. 239)**: A textless 3-line fan figure with no labeled nodes or arrows is emitted as a deterministic local vector PDF fallback (`diagrams/fallback_p239_i01.pdf`) and reported separately from semantic `tikz-cd` reconstructions.
- **Inline spacing & edge-case polish**: A few complex dense math lines or dense multi-arrow diagrams may benefit from targeted geometric refinements while remaining editable LaTeX/`tikz-cd` source.
