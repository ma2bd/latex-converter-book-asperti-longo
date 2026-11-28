# Technical Forensic Report: *Categories, Types, and Structures* (Asperti & Longo, 1991)

## 1. Source PDF Identity & Metadata

| Property | Value |
|---|---|
| File | `inputs/book.pdf` (downloaded from `https://www.di.ens.fr/users/longo/files/CategTypesStructures/book.pdf`) |
| Size | `1,679,752` bytes (1.60 MiB) |
| SHA-256 | `24d6d859415a9c155047f10b2a3750b9cac591831e2df42ff94ec43c5e58baf0` |
| PDF Version | `1.3` |
| Page Count | `300` (all pages uniform A4: `595.0 x 842.0` pt) |
| Original Authoring Software | `Microsoft Word 5.1 Fr: LaserWriter 8 F1-8.3.3` (Classic Mac OS) |
| PDF Producer | `Acrobat Distiller 5.0 (Windows)` |
| Creation / Mod Date | `D:20030831125553+03'00'` |
| Title Metadata | `title.intro.contents` |
| PDF Bookmarks / Outline | None (`0` entries) |
| Type 3 Fonts | None (`0` pages) |
| Form XObjects | None (`0`) |
| Replacement Characters (`U+FFFD`) | `0` across all `590,434` extracted characters |

## 2. Font & Encoding Architecture

The entire 300-page PDF uses only **11 distinct font objects** (10 subsetted TrueType fonts + 1 subsetted Type 1 Courier font). Acrobat Distiller 5.0 split font subsets by encoding:

| Font Subset | Subtype | Encoding | ToUnicode | Embedded | Pages | Role |
|---|---|---|---|---|---|---|
| `/ACFBBL+Times-Roman` | TrueType | WinAnsiEncoding | No | FontFile2 | 300 | Main body prose, inline/displayed math variables, page numbers |
| `/ACFEKE+Times-Bold` | TrueType | WinAnsiEncoding | No | FontFile2 | 286 | Headings, theorem labels, bold category names (`\mathbf{C}`, `\mathbf{Set}`) |
| `/ACEPED+Symbol` | Type0 (CIDFontType2) | Identity-H | **Yes** | FontFile2 | 284 | Non-WinAnsi math glyphs (Greek, arrows, logic/set ops, Apple PUA delimiters) |
| `/ACFKFF+Symbol` | TrueType | WinAnsiEncoding | No | FontFile2 | 266 | WinAnsi math glyphs (`°`, `×`, `µ`, ASCII punctuation/digits in Symbol) |
| `/ACFBMG+Times-Italic` | TrueType | WinAnsiEncoding | No | FontFile2 | 226 | Theorem/definition/lemma/proposition bodies, emphasis |
| `/ACFJNB+Times-BoldItalic` | TrueType | WinAnsiEncoding | No | FontFile2 | 169 | Defined terms and category names inside italic theorem bodies |
| `/ACFJKI+Times-Roman` | TrueType | **MacRomanEncoding** | No | FontFile2 | 64 | Primarily byte `0xFB` (`˚`, `U+02DA`) shifted `-3pt` for composition `\circ` |
| `/ACFKAE+Times-Italic` | TrueType | **MacRomanEncoding** | No | FontFile2 | 29 | Italic `˚` (`U+02DA`) shifted `-3pt` for composition `\circ` |
| `/ACFCAE+Helvetica` | TrueType | WinAnsiEncoding | No | FontFile2 | 23 | Subtitle (14pt) and sans-serif theory/combinator constants (`T`, `Th`, `I`, `S`, `K`, `R`, `P` at 12.5pt) |
| `/ACFBOF+Helvetica-Bold` | TrueType | WinAnsiEncoding | No | FontFile2 | 15 | Title page (24pt/14pt) and chapter titles (14pt) |
| `/ADDJKA+Courier` | Type1 | WinAnsiEncoding | No | FontFile3 | 1 | Two literal characters (`A`, `B` at 10pt) |

### Key Font & Glyph Findings

1. **Subsetted TrueType `cmap` truncation**: Acrobat Distiller 5.0 writes TrueType `cmap` subtables 6 bytes shorter than their declared length (triggering `fontTools` errors when parsing raw `cmap`), but PyMuPDF (`rawdict`) and `pdfplumber` decode every single glyph consistently via `ToUnicode` (for `/ACEPED+Symbol`), `WinAnsiEncoding`, and `MacRomanEncoding`.
2. **Complete character inventory**: Across all 590,434 glyphs, there are only **104 distinct Symbol glyphs** and **11 distinct non-ASCII Times glyphs**.
3. **Critical special glyphs & conventions**:
   - **Composition (`\circ`)**: Encoded in two distinct ways:
     1. `U+02DA` (`˚`, MacRoman `0xFB` in `/ACFJKI+Times-Roman` and `/ACFKAE+Times-Italic`, 863 occurrences) shifted down `-3.0pt` (`-0.25 em`).
     2. `U+00B0` (`°`, WinAnsi `0xB0` in `/ACFKFF+Symbol`, 1,895 occurrences), used both as binary composition (`f \circ g`) and as superscript lifting (`a^\circ`, `e^\circ`).
   - **Apple PUA extensible delimiters** (in `/ACEPED+Symbol`, 44 occurrences total):
     - `U+F8EE` = `\lceil`, `U+F8F0` = `\lfloor`, `U+F8F9` = `\rceil`, `U+F8FB` = `\rfloor` (page 106).
     - `U+F8E7` + `U+F8FA` = `\vdash` turnstile (pages 199, 233, 234).
   - **Stray control character `U+001F` (`0x1F` in `/ACFKFF+Symbol`, 37 occurrences)**: Renders as a missing-glyph empty box `□` in the source PDF itself (e.g., page 21 `id_{a□⊗b}`, page 224 `□⇒`). These are explicitly tracked as `INTENTIONALLY_EXCLUDED` (`source_control_char_0x1f`) so no garbage glyph leaks into LaTeX while preserving 100% glyph disposition accounting.
   - **QED / end-of-proof marker**: `U+2666` (`♦`, 112 occurrences) in Symbol font.
   - **Symbol-font Greek vs Latin lookalikes**: Mac Word occasionally left the Symbol font active when typing uppercase Latin letters (`T` -> `U+03A4`, `A` -> `U+0391`, `B` -> `U+0392`, etc.) or digits. Uppercase Greek lookalikes map to their mathematical glyphs while distinct Greek letters (`\Gamma`, `\Delta`, `\Theta`, `\Lambda`, `\Xi`, `\Pi`, `\Sigma`, `\Phi`, `\Psi`, `\Omega`, lowercase `\alpha..\omega`, distinct `\varphi` vs `\phi`) are strictly preserved.
   - **Multi-character logical operators**: Turnstile `|-` (`\vdash`), linear implication `—o` / `–o` (`\multimap`), compatibility `⇑` (`\Uparrow`), negation `~`.

## 3. Mathematical Layout & Vector Graphics Representation

### Subscripts and Superscripts
Inspection of raw PDF content streams (e.g., page 21) shows that Microsoft Word 5.1 encoded subscripts and superscripts primarily by **vertical baseline shifts (`TD` with `dy = ±0.25 em = ±3.0 pt`) at full 12pt font size**, and occasionally at 10pt/9pt. Geometric baseline clustering relative to the dominant line baseline therefore cleanly distinguishes main-line tokens, subscripts (`dy > +1.5 pt` in top-down coordinates), superscripts (`dy < -1.5 pt`), and stacked/nested scripts.

### Vector Graphics (`631` drawing objects across `110` pages)
Classification of every vector drawing in the 300-page PDF yields exactly four categories:
1. **White image background rectangles** (`fill=(1,1,1)`, no stroke): Backing boxes behind bitmap diagrams; ignored after pairing with their image.
2. **Word underlines** (~480 thin horizontal stroked lines, `w ≈ 0.804 pt`, sitting `~1.5–3.0 pt` below text baselines on ~100 pages, e.g., pages 56, 163, 243): Deterministically bound to overlapping text spans to emit `\underline{...}`.
3. **Vector commutative diagrams** (**11 diagrams across 5 pages**: pp. 75, 76, 79, 91, 237): Composed of thin filled rectangles (`1pt` thick shafts) or diagonal segments + filled arrowhead polygons (`['l','l','l','l','l']` or `['l','c','c']`) + standard PDF text glyphs for objects and arrow labels. These are reconstructed deterministically by a geometric graph parser into editable `tikz-cd` environments.
4. **Vector overbraces & inference bars**:
   - **3 Bezier overbraces** (`\overbrace{...}^{n}`) on page 85.
   - **2 long stroked horizontal bars** (pp. 89, 90) serving as inference-rule bars alongside underscore-based inference bars (`_____`) found throughout Chapters 4.4, 8.3–8.4, and 11.1.

### Raster Images (`130` images across `81` pages)
There are `130` 1-bit monochrome bitmap images (`72 dpi` non-antialiased Classic Mac QuickDraw/MacDraw PICT captures embedded in Word 5.1) distributed across `81` pages. Because these bitmaps are exact 1-bit pixel patterns from a fixed Classic Mac font and arrow set (no anti-aliasing or scan noise), the pipeline includes a deterministic exact-hash QuickDraw glyph recognizer (`src/pdf2latex/diagrams/mac_bitmap_font.py`) and geometric raster arrow/graph parser (`src/pdf2latex/diagrams/raster_parser.py`) that reconstructs **111 / 130** raster diagrams into editable `tikz-cd` environments (including globular 2-cell natural-transformation diagrams). The remaining **19 / 130** figures (dense/complex diagrams failing strict label/graph quality gates, non-commutative illustrations, and the textless 3-line fan on source page 239) are emitted as deterministic locally generated vector PDF fallbacks (`diagrams/fallback_p*.pdf`), reported separately from semantic `tikz-cd` reconstructions.

## 4. Document Hierarchy & Typography

- **Running header**: Centered 10pt Times-Roman at `y ∈ [40, 62]` pt. Stripped from body text while recording provenance.
- **Running footer (page number)**: Centered 12pt Times-Roman at `y ∈ [785, 815]` pt (`I`–`VII` on PDF pp. 1–7; `1`–`293` on PDF pp. 8–300, with `pdf_page = printed_page + 7`).
- **Front matter** (PDF pp. 1–7): Title page (p. 1), Introduction (pp. 2–4), Table of Contents (pp. 5–7).
- **Main matter** (PDF pp. 8–289):
  - **Part I: Categories and Structures** — Chapters 1–7 (pp. 8–172, including Chapter 7 Appendix on p. 165).
  - **Part II: Types as Objects** — Chapters 8–12 (pp. 173–289).
- **Back matter** (PDF pp. 290–300): **Bibliography** (author-year `[YYYY]` hanging-indent entries).
- **Theorem-like environments**: Consistently formatted with bold number + type (`1.1.1 Definition`, `1.4.3 Proposition`, `9.6.9 Lemma`, `9.6.19 Theorem`, `Corollary`, `Remark`, `Examples`, `Exercise`/`Exercises`, `Proof`), with italic body for formal statements and `♦` ending proofs.
- **Tables**: Two multi-column tables: the Chapter 1.1 introductory category table (`Category | Objects | Morphisms`) on PDF page 9, and the tab-aligned 6-column transition table on PDF page 226 (Section 9.4, Categorical Abstract Machine).
- **Footnotes**: `0` footnotes found in the book.

## 5. Staged Pipeline Architecture

```text
inputs/book.pdf
  -> extract/      : Page-level glyph (rawdict + content-stream font metadata), vector path, and image extraction
  -> fonts/        : Deterministic Symbol/MacRoman/WinAnsi/Helvetica/PUA glyph mapping & disposition tracking
  -> geometry/     : Coordinate normalization, anchor-weighted baseline clustering, underline binding, vector arrow/overbrace grouping
  -> layout/       : Header/footer filtering, hard-return/outdent list & paragraph grouping, inference-rule & table detection, diagram segmentation
  -> mathematics/  : Structured math AST (Sequence, Symbol, Identifier, Script, Fraction, Overbrace, Underline, Delimited, InferenceRule)
  -> diagrams/     : Vector diagram graph parser + 72-dpi QuickDraw raster parser -> editable tikz-cd (plus 19 local vector fallbacks)
  -> document/     : Front matter, Parts, Chapters, Sections, amsthm/faithful environments, BibTeX parser & citation linker, cross-refs
  -> emit/         : Idiomatic (default) and faithful deterministic LaTeX emitter (main.tex, preamble.tex, macros.tex, chapters/, bibliography.bib)
  -> validate/     : 100% glyph accounting, math checks, pdflatex + bibtex + fixed-point makeindex compilation, benchmark & determinism checks
```
