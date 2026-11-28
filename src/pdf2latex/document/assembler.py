"""Assemble analyzed PageLayouts into a complete semantic book tree with cross-page merging and cross-references."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pdf2latex.document.bibtex import (
    BibRecord,
    build_citation_index,
    link_in_text_citations,
    parse_bib_entry,
)
from pdf2latex.emit.errata import apply_errata_to_chapter
from pdf2latex.emit.idiomatic import idiomatic_transform_lines, to_title_case
from pdf2latex.layout import LayoutBlock, PageLayout
from pdf2latex.model import RasterImage
from pdf2latex.profile import BookProfile

_ENV_NORMALIZE = {
    "definition": ("definition", "Definition", "def"),
    "proposition": ("proposition", "Proposition", "prop"),
    "lemma": ("lemma", "Lemma", "lem"),
    "theorem": ("theorem", "Theorem", "thm"),
    "corollary": ("corollary", "Corollary", "cor"),
    "remark": ("remark", "Remark", "rem"),
    "remarks": ("remark", "Remarks", "rem"),
    "example": ("example", "Example", "ex"),
    "examples": ("example", "Examples", "ex"),
    "exercise": ("exercise", "Exercise", "exer"),
    "exercises": ("exercise", "Exercises", "exer"),
    "fact": ("proposition", "Fact", "fact"),
    "observation": ("remark", "Observation", "obs"),
    "conventions": ("remark", "Conventions", "conv"),
    "notation": ("remark", "Notation", "not"),
    "references": ("references", "References", "ref"),
    "note": ("remark", "Note", "note"),
}

_FORMAL_STATEMENT_ENVS = {"definition", "proposition", "lemma", "theorem", "corollary"}


@dataclass
class ChapterDoc:
    number: int
    part_number: int
    title: str
    start_page: int
    body_lines: list[str] = field(default_factory=list)
    sections: list[tuple[str, str]] = field(default_factory=list)
    theorem_count: int = 0
    proof_count: int = 0
    vector_diagram_count: int = 0
    raster_diagram_count: int = 0
    fallback_diagram_count: int = 0
    inference_rule_count: int = 0
    table_count: int = 0


@dataclass
class AssembledBook:
    title_lines: list[LayoutBlock] = field(default_factory=list)
    intro_blocks: list[LayoutBlock] = field(default_factory=list)
    chapters: list[ChapterDoc] = field(default_factory=list)
    bib_entries: list[tuple[str, str, int]] = field(default_factory=list)  # (key, latex, page)
    bib_records: list[BibRecord] = field(default_factory=list)
    defined_labels: dict[str, str] = field(default_factory=dict)  # (kind:num) -> label
    fallback_images: list[RasterImage] = field(default_factory=list)
    all_page_layouts: list[PageLayout] = field(default_factory=list)
    unresolved_refs: list[str] = field(default_factory=list)
    style: str = "idiomatic"
    apply_errata: bool = True
    errata_applied: list[str] = field(default_factory=list)
    errata_unmatched: list[str] = field(default_factory=list)


def _should_merge_cross_page(prev: LayoutBlock, nxt: LayoutBlock) -> bool:
    """Return True if two adjacent blocks across a page boundary are a single broken paragraph
    (including unnumbered remarks/examples/exercises, theorem statements, proofs, or list items
    that break mid-sentence across a page turn)."""
    if prev.kind not in ("paragraph", "unnumbered_env", "theorem_start", "proof_start", "list_item") or nxt.kind != "paragraph":
        return False
    if nxt.page != prev.page + 1:
        return False
    if prev.has_qed or not prev.latex.strip():
        return False
    if prev.kind == "theorem_start" and prev.is_italic_body != nxt.is_italic_body:
        return False
    p_raw = prev.raw_text.rstrip()
    n_raw = nxt.raw_text.lstrip()
    if not p_raw or not n_raw:
        return False
    # If previous ended with clear sentence terminator and next is indented, do NOT merge
    nxt_x0 = float(nxt.meta.get("x0", 57.0))
    if p_raw[-1] in ".?!:" and nxt_x0 >= 68.0:
        return False
    # For non-paragraph containers (remark*, example*, etc.), require an actual mid-sentence break
    # so a new post-remark paragraph starting on the next page is never pulled inside the remark.
    if prev.kind != "paragraph":
        return p_raw[-1] not in ".?!:" and nxt_x0 < 68.0
    # If previous did not end with sentence terminator, or next starts with lowercase letter at left margin
    if p_raw[-1] not in ".?!:" and nxt_x0 < 68.0:
        return True
    if n_raw[0].islower() and nxt_x0 < 68.0:
        return True
    return False


def _make_bib_key(raw_text: str, existing: set[str]) -> str:
    """Generate a deterministic, clean citation key from a bibliography entry."""
    m_yr = re.search(r"\[(\d{4}[a-z]?)\]", raw_text)
    year = m_yr.group(1) if m_yr else "nd"
    m_auth = re.match(r"([A-Za-zÀ-ÖØ-öø-ÿ'-]+)", raw_text.strip())
    author = re.sub(r"[^A-Za-z]", "", m_auth.group(1)) if m_auth else "Anon"
    base = f"{author}{year}"
    key = base
    suffix = 2
    while key in existing:
        key = f"{base}_{suffix}"
        suffix += 1
    existing.add(key)
    return key


def _render_blocks_to_latex(
    blocks: list[LayoutBlock],
    chapter: ChapterDoc,
    defined_labels: dict[str, str],
    fallback_images: list[RasterImage],
    *,
    style: str = "idiomatic",
) -> list[str]:
    """Convert an ordered stream of LayoutBlocks within a chapter into idiomatic or faithful LaTeX lines."""
    out: list[str] = []
    open_env: str | None = None  # None, "proof", or formal theorem env name
    open_list: str | None = None  # None, "itemize", "enumerate"
    last_page = -1
    idiomatic = style == "idiomatic"

    def close_list() -> None:
        nonlocal open_list
        if open_list is not None:
            out.append(f"\\end{{{open_list}}}")
            out.append("")
            open_list = None

    def close_env() -> None:
        nonlocal open_env
        close_list()
        if open_env is not None:
            out.append(f"\\end{{{open_env}}}")
            out.append("")
            open_env = None

    def strip_blank_before_display() -> None:
        """Remove blank lines between preceding prose and display math/diagrams so TeX never inserts empty paragraphs."""
        # Walk back past `%` comment lines; if preceded by `""` after prose/env-start, remove that `""`.
        idx = len(out) - 1
        while idx >= 0 and out[idx].startswith("%"):
            idx -= 1
        if idx >= 1 and out[idx] == "":
            prev = out[idx - 1].strip()
            if prev and not prev.startswith(("\\section", "\\subsection", "\\chapter", "\\label", "\\end{")):
                out.pop(idx)

    def _extract_display_inner(tex: str) -> list[str]:
        s = tex.strip()
        if s.startswith(r"\[") and s.endswith(r"\]"):
            body = s[2:-2].strip()
            return [body] if body else []
        if s.startswith(r"\begin{gather*}") and s.endswith(r"\end{gather*}"):
            body = s[len(r"\begin{gather*}") : -len(r"\end{gather*}")].strip()
            return [ln.rstrip("\\ ").strip() for ln in body.splitlines() if ln.strip()]
        return [s]

    # Coalesce immediately adjacent display_math blocks (including across page boundaries) into one gather* block
    merged_blocks: list[LayoutBlock] = []
    for blk in blocks:
        if (
            blk.kind == "display_math"
            and merged_blocks
            and merged_blocks[-1].kind == "display_math"
            and not merged_blocks[-1].has_qed
        ):
            prev_blk = merged_blocks[-1]
            eqs = _extract_display_inner(prev_blk.latex) + _extract_display_inner(blk.latex)
            if eqs:
                new_tex = (
                    "\\[\n" + eqs[0] + "\n\\]"
                    if len(eqs) == 1
                    else "\\begin{gather*}\n" + " \\\\\n".join(eqs) + "\n\\end{gather*}"
                )
                merged_blocks[-1] = LayoutBlock(
                    kind="display_math",
                    page=prev_blk.page,
                    y0=prev_blk.y0,
                    y1=blk.y1,
                    bbox=prev_blk.bbox.union(blk.bbox),
                    latex=new_tex,
                    has_qed=prev_blk.has_qed or blk.has_qed,
                )
                continue
        merged_blocks.append(blk)

    for bi, blk in enumerate(merged_blocks):
        if blk.page != last_page:
            out.append(f"% --- Source PDF page {blk.page} ---")
            last_page = blk.page

        if blk.kind == "chapter_heading":
            # Handled at chapter boundary
            continue

        if blk.kind == "major_heading":
            close_env()
            if blk.raw_text.lower() == "appendix":
                out.append(r"\section*{Appendix}")
                out.append(r"\addcontentsline{toc}{section}{Appendix}")
                out.append("")
            continue

        if blk.kind == "section_heading":
            close_env()
            num = str(blk.meta.get("number", ""))
            lbl = f"sec:{num}" if num else ""
            if lbl:
                defined_labels[f"section:{num}"] = lbl
            chapter.sections.append((num, blk.raw_text))
            out.append(f"\\section{{{blk.latex}}}")
            if lbl:
                out.append(f"\\label{{{lbl}}}")
            out.append("")
            continue

        if blk.kind == "subsection_heading":
            close_env()
            num = str(blk.meta.get("number", ""))
            lbl = f"subsec:{num}" if num else ""
            if lbl:
                defined_labels[f"section:{num}"] = lbl
                defined_labels[f"subsection:{num}"] = lbl
            if num:
                out.append(f"\\subsection{{{blk.latex}}}")
                out.append(f"\\label{{{lbl}}}")
            else:
                out.append(f"\\subsection*{{{blk.latex}}}")
            out.append("")
            continue

        if blk.kind == "theorem_start":
            close_env()
            env_key = str(blk.meta.get("env", "definition"))
            num = str(blk.meta.get("number", ""))
            # Normalize missing-chapter-prefix 2-part headers (e.g. `1.2 Examples` in Ch. 3 -> `3.1.2`)
            if re.match(r"^\d+\.\d+$", num) and chapter.number > 0:
                num = f"{chapter.number}.{num}"
            env_type, display_name, lbl_prefix = _ENV_NORMALIZE.get(
                env_key, ("remark", env_key.title(), "rem")
            )
            lbl = f"{lbl_prefix}:{num}"
            defined_labels[f"{env_type}:{num}"] = lbl
            defined_labels[f"{env_key}:{num}"] = lbl
            chapter.theorem_count += 1

            is_formal = env_type in _FORMAL_STATEMENT_ENVS
            opt_title = str(blk.meta.get("title", "")).strip()
            if idiomatic:
                tex_env = env_type if env_type in (
                    "definition", "proposition", "lemma", "theorem", "corollary",
                    "remark", "example", "exercise",
                ) else "remark"
                if opt_title:
                    out.append(f"\\begin{{{tex_env}}}[{opt_title}]")
                else:
                    out.append(f"\\begin{{{tex_env}}}")
                out.append(f"\\label{{{lbl}}}")
            else:
                tex_env = "bookformal" if is_formal else "bookremark"
                disp = opt_title or display_name
                out.append(f"\\begin{{{tex_env}}}{{{disp}}}{{{num}}}")
                out.append(f"\\label{{{lbl}}}")
            if blk.latex:
                out.append(blk.latex)
            nxt_blk = merged_blocks[bi + 1] if bi + 1 < len(merged_blocks) else None
            keep_open_for_list = not is_formal and not blk.latex and nxt_blk is not None and nxt_blk.kind == "list_item"
            if (blk.has_qed or not is_formal) and not keep_open_for_list:
                out.append(f"\\end{{{tex_env}}}")
                out.append("")
            else:
                open_env = tex_env
            continue

        if blk.kind == "proof_start":
            close_env()
            chapter.proof_count += 1
            out.append(r"\begin{proof}")
            if blk.latex:
                out.append(blk.latex)
            if blk.has_qed:
                out.append(r"\end{proof}")
                out.append("")
            else:
                open_env = "proof"
            continue

        if blk.kind == "unnumbered_env":
            close_env()
            env_key = str(blk.meta.get("env", "remark"))
            title = str(blk.meta.get("title", "Remark"))
            if env_key == "references":
                out.append(r"\paragraph{References.}" + (" " + blk.latex if blk.latex else ""))
                out.append("")
            else:
                chapter.theorem_count += 1
                nxt_blk = merged_blocks[bi + 1] if bi + 1 < len(merged_blocks) else None
                keep_open_for_list = (
                    nxt_blk is not None
                    and nxt_blk.kind in ("list_item", "display_math")
                    and (not blk.latex or env_key in ("exercises", "examples", "remarks"))
                )
                if idiomatic and env_key in (
                    "example", "examples", "exercise", "exercises",
                    "remark", "remarks", "notation", "conventions", "note",
                ):
                    star_env = f"{env_key}*"
                    out.append(f"\\begin{{{star_env}}}")
                    if blk.latex:
                        out.append(blk.latex)
                    if keep_open_for_list:
                        open_env = star_env
                    else:
                        out.append(f"\\end{{{star_env}}}")
                        out.append("")
                else:
                    out.append(f"\\begin{{bookunnumbered}}{{{title}}}")
                    if blk.latex:
                        out.append(blk.latex)
                    if keep_open_for_list:
                        open_env = "bookunnumbered"
                    else:
                        out.append(r"\end{bookunnumbered}")
                        out.append("")
            continue

        if blk.kind == "list_item":
            marker = str(blk.meta.get("marker", "-"))
            is_bullet = marker in ("-", "–", "•")
            desired_list = "itemize" if is_bullet else "enumerate"
            # If we are inside a formal theorem/definition and encounter an upright non-italic list item, close it
            if open_env in ("bookformal", "definition", "proposition", "lemma", "theorem", "corollary") and not blk.is_italic_body:
                close_env()
            if open_list != desired_list:
                close_list()
                open_list = desired_list
                # If a list starts immediately inside a theorem/proof with no preceding body line,
                # insert `\leavevmode` so item 1 starts cleanly on a new line below the heading.
                if open_env is not None and out and (
                    out[-1].startswith("\\begin{") or out[-1].startswith("\\label{")
                ):
                    out.append(r"\leavevmode\nopagebreak")
                if desired_list == "enumerate":
                    # If this enumeration starts at `2.` and the immediately preceding prose line
                    # contained an inline ` 1. ...` (e.g. Def 2.4.1.5 `bijective and 1. ...`), split
                    # `1.` into the first `\item`! Otherwise preserve `start=N` for resumed lists.
                    m_num = re.match(r"^(\d+)[.)]$", marker)
                    start_n = int(m_num.group(1)) if m_num else 1
                    promoted_first_item: str | None = None
                    if start_n == 2:
                        # Look back at the immediately preceding non-blank, non-comment line
                        p_idx = len(out) - 1
                        while p_idx >= 0 and (out[p_idx] == "" or out[p_idx].startswith("%")):
                            p_idx -= 1
                        if p_idx >= 0 and not out[p_idx].startswith("\\"):
                            m_inl1 = re.match(r"^(.*?\S)\s+1\.\s+(.+)$", out[p_idx])
                            if m_inl1:
                                out[p_idx] = m_inl1.group(1)
                                promoted_first_item = m_inl1.group(2)
                                start_n = 1
                    if start_n > 1:
                        out.append(f"\\begin{{enumerate}}[label=\\arabic*.,start={start_n}]")
                    else:
                        out.append(r"\begin{enumerate}[label=\arabic*.]")
                    if promoted_first_item is not None:
                        if promoted_first_item.startswith("["):
                            promoted_first_item = "{}" + promoted_first_item
                        out.append(f"  \\item {promoted_first_item}")
                else:
                    out.append(r"\begin{itemize}")
            item_body = blk.latex
            if item_body.startswith("["):
                item_body = "{}" + item_body
            # Preserve non-arabic markers; in idiomatic mode format roman/lettered labels as `(i)`, `(ia)`, `(a)`
            if not is_bullet and not re.match(r"^\d+\.$", marker):
                disp_marker = marker
                if idiomatic:
                    m_rom = re.match(r"^([ivx]+[a-d]?|[a-d])[.)]$", marker)
                    if m_rom:
                        disp_marker = f"({m_rom.group(1)})"
                out.append(f"  \\item[{disp_marker}] {item_body}")
            else:
                out.append(f"  \\item {item_body}")
            if blk.has_qed and open_env == "proof":
                close_env()
            continue

        if blk.kind == "qed_only":
            close_list()
            if open_env == "proof":
                close_env()
            continue

        if blk.kind == "display_math":
            # Keep display math inside an open list item when the list continues right after!
            nxt = merged_blocks[bi + 1] if bi + 1 < len(merged_blocks) else None
            stays_in_list = open_list is not None and nxt is not None and nxt.kind == "list_item"
            if not stays_in_list:
                close_list()
            strip_blank_before_display()
            out.append(blk.latex)
            if blk.has_qed and open_env == "proof":
                close_env()
            elif not stays_in_list:
                # Omit blank line after display math if the next paragraph is a lowercase/punctuation continuation
                is_cont = (
                    nxt is not None
                    and nxt.kind == "paragraph"
                    and bool(nxt.latex)
                    and (nxt.latex[0].islower() or nxt.latex[0] in ("(", ",", ";", "$"))
                )
                if not is_cont:
                    out.append("")
            continue

        if blk.kind == "inference_rule":
            close_list()
            strip_blank_before_display()
            chapter.inference_rule_count += len(blk.inference_rules)
            out.append(blk.latex)
            out.append("")
            continue

        if blk.kind == "vector_diagram":
            close_list()
            strip_blank_before_display()
            chapter.vector_diagram_count += 1
            if blk.diagram is not None:
                out.append(f"% Reconstructed vector diagram {blk.diagram.diagram_id} (source p. {blk.page})")
            out.append(blk.latex)
            out.append("")
            continue

        if blk.kind == "raster_diagram" and blk.image is not None:
            close_list()
            strip_blank_before_display()
            chapter.raster_diagram_count += 1
            out.append(
                f"% Reconstructed 1-bit raster diagram {blk.image.image_id} -> tikz-cd (source p. {blk.page})"
            )
            out.append(blk.latex)
            out.append("")
            continue

        if blk.kind == "diagram_fallback" and blk.image is not None:
            close_list()
            chapter.fallback_diagram_count += 1
            fallback_images.append(blk.image)
            img = blk.image
            w_in = round(min(img.bbox.width / 72.0, 5.8), 2)
            out.append(
                f"% DIAGRAM FALLBACK (raster source): {img.image_id}, page {img.page}, "
                f"bbox={img.bbox.to_dict()}"
            )
            out.append(r"\begin{center}")
            out.append(f"  \\includegraphics[width={w_in}in]{{diagrams/fallback_{img.image_id}.pdf}}")
            out.append(r"\end{center}")
            out.append("")
            continue

        if blk.kind == "table":
            close_list()
            chapter.table_count += 1
            out.append(blk.latex)
            out.append("")
            continue

        if blk.kind == "paragraph":
            close_list()
            if open_env in ("bookformal", "definition", "proposition", "lemma", "theorem", "corollary") and not blk.is_italic_body:
                close_env()
            elif open_env is not None and (
                open_env.endswith("*") or open_env in ("bookunnumbered", "bookremark", "example", "exercise", "remark")
            ):
                close_env()
            out.append(blk.latex)
            out.append("")
            if blk.has_qed and open_env == "proof":
                close_env()
            continue

    close_env()
    return out


_CROSSREF_RE = re.compile(
    r"\b(definition|proposition|lemma|theorem|corollary|remark|section)\s+(\d+\.\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)


def _resolve_cross_references(
    lines: list[str],
    defined_labels: dict[str, str],
    *,
    use_cleveref: bool = True,
) -> list[str]:
    """Replace unambiguous textual references with `\\cref{...}` (idiomatic) or `\\ref{...}` (faithful)."""
    resolved: list[str] = []
    for ln in lines:
        if ln.startswith("%") or ln.startswith("\\section") or ln.startswith("\\subsection") or ln.startswith("\\label"):
            resolved.append(ln)
            continue

        def repl(m: re.Match[str]) -> str:
            word = m.group(1)
            num = m.group(2)
            key = f"{word.lower()}:{num}"
            lbl = defined_labels.get(key)
            if lbl:
                if use_cleveref:
                    cmd = r"\Cref" if word[0].isupper() else r"\cref"
                    return f"{cmd}{{{lbl}}}"
                return f"{word}~\\ref{{{lbl}}}"
            return m.group(0)

        resolved.append(_CROSSREF_RE.sub(repl, ln))
    return resolved


def assemble_document(
    page_layouts: list[PageLayout],
    profile: BookProfile,
    *,
    style: str = "idiomatic",
    apply_errata: bool = True,
) -> AssembledBook:
    """Assemble all analyzed PageLayouts into front matter, chapters, and bibliography."""
    book = AssembledBook(all_page_layouts=page_layouts, style=style, apply_errata=apply_errata)

    # Flatten blocks in order and merge cross-page split paragraphs
    all_blocks: list[LayoutBlock] = []
    for pl in page_layouts:
        for blk in pl.blocks:
            if all_blocks and _should_merge_cross_page(all_blocks[-1], blk):
                prev = all_blocks[-1]
                prev.latex = prev.latex + "\n% (continued on source page " + str(blk.page) + ")\n" + blk.latex
                prev.raw_text = prev.raw_text + " " + blk.raw_text
                prev.has_qed = prev.has_qed or blk.has_qed
            else:
                all_blocks.append(blk)

    # Partition blocks into FrontMatter (title + intro), Chapters (1..12), and Bibliography
    bib_start = profile.bibliography_start_page
    chapter_blocks: list[tuple[int, str, int, list[LayoutBlock]]] = []
    cur_chap_num = 0
    cur_chap_title = ""
    cur_chap_page = 0
    cur_blocks: list[LayoutBlock] = []
    bib_keys: set[str] = set()

    has_book_frontmatter = any(b.kind == "title_line" for b in all_blocks) or any(
        b.page in (2, 3, 4) and b.kind == "major_heading" and b.raw_text.upper() == "INTRODUCTION"
        for b in all_blocks
    )

    for blk in all_blocks:
        if blk.kind == "title_line":
            book.title_lines.append(blk)
            continue
        if has_book_frontmatter and blk.page in (2, 3, 4):
            book.intro_blocks.append(blk)
            continue
        if has_book_frontmatter and blk.page in (5, 6, 7):
            continue
        if blk.page >= bib_start:
            if blk.kind == "bib_entry":
                key = _make_bib_key(blk.raw_text, bib_keys)
                book.bib_entries.append((key, blk.latex, blk.page))
                book.bib_records.append(parse_bib_entry(key, blk.latex, blk.raw_text, blk.page))
            continue

        if blk.kind == "chapter_heading":
            if cur_chap_num > 0:
                chapter_blocks.append((cur_chap_num, cur_chap_title, cur_chap_page, cur_blocks))
            cur_chap_num = int(blk.meta.get("number", cur_chap_num + 1))
            raw_title = blk.latex or f"Chapter {cur_chap_num}"
            cur_chap_title = to_title_case(raw_title) if style == "idiomatic" else raw_title
            cur_chap_page = blk.page
            cur_blocks = []
            continue

        if cur_chap_num == 0:
            # Running on a partial page range without a Chapter heading -> synthesize chapter bucket
            cur_chap_num = 1
            cur_chap_title = f"Pages {blk.page}--{page_layouts[-1].page_ir.page}"
            cur_chap_page = blk.page
        cur_blocks.append(blk)

    if cur_chap_num > 0 and cur_blocks:
        chapter_blocks.append((cur_chap_num, cur_chap_title, cur_chap_page, cur_blocks))

    # Build ChapterDoc objects and render their bodies
    for cnum, ctitle, cpage, cblks in chapter_blocks:
        part_num = 1 if cnum <= 7 else 2
        chap = ChapterDoc(number=cnum, part_number=part_num, title=ctitle, start_page=cpage)
        chap.body_lines = _render_blocks_to_latex(
            cblks, chap, book.defined_labels, book.fallback_images, style=style
        )
        book.chapters.append(chap)

    # Second pass: resolve cross-references, link citations, and apply idiomatic transforms
    cite_index = build_citation_index(book.bib_records) if style == "idiomatic" else {}
    for chap in book.chapters:
        chap.body_lines = _resolve_cross_references(
            chap.body_lines, book.defined_labels, use_cleveref=(style == "idiomatic")
        )
        if style == "idiomatic":
            chap.body_lines = link_in_text_citations(chap.body_lines, cite_index)
            chap.body_lines = idiomatic_transform_lines(chap.body_lines)
        if apply_errata:
            chap.body_lines, applied_ids, unmatched_ids = apply_errata_to_chapter(
                chap.number, chap.body_lines
            )
            book.errata_applied.extend(applied_ids)
            book.errata_unmatched.extend(unmatched_ids)

    return book
