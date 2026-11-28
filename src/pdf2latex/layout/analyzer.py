"""Deterministic page layout analyzer converting PageIR into typed LayoutBlocks in reading order."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pdf2latex.diagrams import DiagramGraph, RasterDiagramResult, parse_raster_diagram, parse_vector_diagrams
from pdf2latex.fonts import MappedKind, map_glyph
from pdf2latex.geometry import (
    LineGlyph,
    OverbraceRegion,
    RuleBar,
    ScriptRole,
    VisualLine,
    build_visual_lines,
    classify_page_primitives,
)
from pdf2latex.mathematics import (
    InferenceRuleNode,
    MathNode,
    parse_display_math_line,
    parse_inference_rule_block,
    parse_mixed_line,
    serialize_math_node,
    serialize_mixed_segments,
)
from pdf2latex.model import BBox, Disposition, Glyph, PageIR, RasterImage
from pdf2latex.profile import BookProfile

_CHAPTER_RE = re.compile(r"^Chapter\s+(\d+)\s*$")
_SUBSECTION_RE = re.compile(r"^(\d+\.\d+\.\d+)(?:\.?\s+|\.(?=[A-Z]))(.+)$")
_SECTION_RE = re.compile(r"^(\d+\.\d+)\.?\s+(.+)$")
_NUMBERED_THEOREM_RE = re.compile(
    r"^(\d+\.(?:A\.\d+|\d+(?:\.\d+){0,2}))\.?\s+(Definition|Proposition|Lemma|Theorem|Corollary|Remarks|Remark|Examples|Example|Exercises|Exercise|Fact|Observation)\.?\s*(.*)$"
)
_NAMED_THEOREM_RE = re.compile(
    r"^(\d+\.\d+\.\d+)\.?\s+((?:[A-Z][a-z]+\s+){1,2})(Lemma|Theorem|Proposition|Corollary|Definition)(?:\s*(\([A-Z]+\)))?\.?\s*(.*)$"
)
_UNNUMBERED_ENV_RE = re.compile(
    r"^(Definition|Proposition|Lemma|Theorem|Corollary|Remarks|Remark|Examples|Example|Exercises|Exercise|Conventions|Notation|References|Note)\b[.:]?\s*(.*)$"
)
_PROOF_RE = re.compile(r"^Proof[.:]*\s*(.*)$")
_LIST_ITEM_RE = re.compile(
    r"^([-–•]|\d{1,2}[.)]|i{1,3}v?[a-d]?[.)]|[a-d][.)]|\(\d{1,2}\)|\((?:i{1,3}v?[a-d]?|[a-d])\))\s+(.+)$"
)
_UNDERSCORE_RUN_RE = re.compile(r"_{4,}")


def _is_valid_list_item(line: VisualLine, prev_line: VisualLine | None = None) -> re.Match[str] | None:
    """Match a genuine list item, rejecting wrapped sentence-ending single-letter math variables
    (e.g. `c. Then there exists...` after `universal from F to`) and parenthetical dash remarks
    (e.g. `- irrelevant -`)."""
    txt = line.stripped_text
    m = _LIST_ITEM_RE.match(txt)
    if not m:
        return None
    marker = m.group(1)
    # Reject parenthetical dash remark `- ... -` (not a bullet list item)
    if marker == "-" and " -" in txt[2:]:
        return None
    # Reject wrapped sentence-ending single-letter math variable `a.`/`b.`/`c.`/`d.` at left body margin
    # when the preceding line ended mid-sentence (no `.?!:;`)
    if re.match(r"^[a-d]\.$", marker) and line.x0 < 66.0 and prev_line is not None:
        ptxt = prev_line.stripped_text
        if ptxt and ptxt[-1] not in ".?!:;":
            return None
    return m


@dataclass
class LayoutBlock:
    """Semantic layout block extracted from a single PDF page in vertical reading order."""

    kind: str
    page: int
    y0: float
    y1: float
    bbox: BBox
    latex: str = ""
    raw_text: str = ""
    meta: dict[str, Any] = field(default_factory=dict)
    diagram: DiagramGraph | None = None
    image: RasterImage | None = None
    inference_rules: list[InferenceRuleNode] = field(default_factory=list)
    table_rows: list[list[str]] = field(default_factory=list)
    has_qed: bool = False
    is_italic_body: bool = False


@dataclass
class PageLayout:
    """Analyzed layout of a single PDF page."""

    page_ir: PageIR
    blocks: list[LayoutBlock] = field(default_factory=list)
    vector_diagrams: list[DiagramGraph] = field(default_factory=list)
    overbraces: list[OverbraceRegion] = field(default_factory=list)


def _strip_header_footer(page_ir: PageIR, profile: BookProfile) -> list[Glyph]:
    """Separate running header/footer glyphs from body glyphs, marking provenance explicitly."""
    header_glyphs: list[Glyph] = []
    footer_glyphs: list[Glyph] = []
    body_glyphs: list[Glyph] = []

    for g in page_ir.glyphs:
        if g.disposition != Disposition.PENDING:
            continue
        if g.baseline_y <= profile.header_y_max and page_ir.page > 1:
            header_glyphs.append(g)
            g.mark(Disposition.EXCLUDED, "running_header")
        elif g.baseline_y >= profile.footer_y_min:
            footer_glyphs.append(g)
            g.mark(Disposition.EXCLUDED, "running_footer")
        else:
            body_glyphs.append(g)

    if header_glyphs:
        header_glyphs.sort(key=lambda g: (g.baseline_y, g.origin_x))
        page_ir.running_header = "".join(g.char for g in header_glyphs).strip()
    if footer_glyphs:
        footer_glyphs.sort(key=lambda g: (g.baseline_y, g.origin_x))
        page_ir.printed_page_label = "".join(g.char for g in footer_glyphs).strip()

    return body_glyphs


_PROSE_STOPWORDS_IN_DISPLAY = {
    "such", "that", "arrow", "arrows", "connective", "connectives", "unary", "binary",
    "bynary", "where", "with", "when", "since", "from", "then", "this", "into", "have",
    "been", "which", "every", "some", "there", "here", "linear", "negation",
    "abbreviation", "following", "diagram", "commutes", "defined", "category", "local",
    "principal", "recursively", "enumerable", "monomials", "variables",
}

_PROSE_CLAUSE_WORDS = {
    "the", "and", "for", "that", "this", "with", "from", "where", "then", "thus", "have",
    "since", "are", "which", "also", "we", "is", "be", "by", "of", "to", "in", "on", "as",
    "if", "or", "it", "not", "all", "can", "may", "use", "one", "has", "does", "set", "let",
    "an", "at", "its", "our", "any", "but", "into", "onto", "over", "under",
} | _PROSE_STOPWORDS_IN_DISPLAY

_DISPLAY_MATH_ID_WHITELIST = {
    "id", "Id", "dom", "cod", "Ob", "Mor", "Hom", "eval", "fst", "snd", "cur", "app",
    "proj", "sup", "inf", "min", "max", "div", "nil", "cons", "push", "swap", "ex",
    "nf", "FV", "Tp", "Term", "DOM", "COD", "COMP", "ID", "PROJ", "PR", "EN", "ER",
    "assoc", "exch", "ins", "unit", "out", "in",
}


_SIDE_JUSTIFICATION_STARTERS = {
    "by", "where", "since", "via", "as", "for", "if", "with", "when", "from", "using", "because",
}


def _strip_side_comment_preview(line: VisualLine) -> str:
    """Read-only helper returning the math portion of a display line before any wide-gap justification comment."""
    non_sp = [(idx, it) for idx, it in enumerate(line.items) if it.glyph.char.strip()]
    if len(non_sp) < 4:
        return line.stripped_text
    for k in range(len(non_sp) - 1):
        idx_a, a = non_sp[k]
        idx_b, b = non_sp[k + 1]
        gap = b.glyph.bbox.x0 - a.glyph.bbox.x1
        if gap >= 5.5:
            tail_txt = "".join(it.glyph.char for it in line.items[idx_b:]).strip()
            words = re.findall(r"[A-Za-z]+", tail_txt)
            if words and (
                (gap >= 12.0 and words[0].lower() in _SIDE_JUSTIFICATION_STARTERS and len(words) >= 2)
                or (words[0].lower() in ("by", "where", "since", "via") and len(words) >= 2)
            ):
                return "".join(it.glyph.char for it in line.items[: idx_a + 1]).strip()
    return line.stripped_text


def _split_leadin_before_continuation_eq(
    line: VisualLine,
    next_line: VisualLine | None,
) -> tuple[VisualLine, VisualLine, list[LineGlyph]] | None:
    """Pure check: if `line` is `<short prose lead-in> <wide gap> <LHS = RHS>` immediately followed
    by a `= RHS2` display continuation line, return (prose_leadin, first_eq_line, gap_items)."""
    if next_line is None or not _is_display_math_line(next_line):
        return None
    ntxt = next_line.stripped_text
    if not ntxt or ntxt[0] not in ("=", "\u2245", "\u2261", "\u2264", "\u2265", "\u21d2"):
        return None
    if next_line.baseline_y - line.baseline_y > 28.0:
        return None
    non_sp = [(idx, it) for idx, it in enumerate(line.items) if it.glyph.char.strip()]
    if len(non_sp) < 6:
        return None
    for k in range(len(non_sp) - 1):
        idx_a, a = non_sp[k]
        idx_b, b = non_sp[k + 1]
        gap = b.glyph.bbox.x0 - a.glyph.bbox.x1
        if gap >= 8.5 or (a.glyph.char == ":" and gap >= 4.5):
            lead_items = line.items[: idx_a + 1]
            eq_items = line.items[idx_b:]
            lead_txt = "".join(it.glyph.char for it in lead_items).strip()
            eq_txt = "".join(it.glyph.char for it in eq_items).strip()
            if (
                2 <= len(lead_txt) <= 45
                and not any(c in lead_txt for c in "=\u2245\u2261")
                and any(c in eq_txt for c in "=\u2245\u2261")
                and any(ch.isalpha() for ch in lead_txt)
            ):
                gap_items = [it for it in line.items[idx_a + 1 : idx_b] if not it.glyph.char.strip()]
                lead_bb = BBox(
                    min(it.glyph.bbox.x0 for it in lead_items),
                    min(it.glyph.bbox.y0 for it in lead_items),
                    max(it.glyph.bbox.x1 for it in lead_items),
                    max(it.glyph.bbox.y1 for it in lead_items),
                )
                eq_bb = BBox(
                    min(it.glyph.bbox.x0 for it in eq_items),
                    min(it.glyph.bbox.y0 for it in eq_items),
                    max(it.glyph.bbox.x1 for it in eq_items),
                    max(it.glyph.bbox.y1 for it in eq_items),
                )
                return (
                    VisualLine(line.page, line.baseline_y, lead_bb, lead_items, line.dominant_font, line.dominant_size),
                    VisualLine(line.page, line.baseline_y, eq_bb, eq_items, line.dominant_font, line.dominant_size),
                    gap_items,
                )
    return None


def _is_display_math_line(line: VisualLine) -> bool:
    """Heuristic (geometric + glyph-font based) to classify an indented pure-math display line."""
    txt = line.stripped_text
    if not txt:
        return False
    # Never classify bullet items or headings as display math
    if _LIST_ITEM_RE.match(txt) or _CHAPTER_RE.match(txt) or _NUMBERED_THEOREM_RE.match(txt):
        return False
    if line.dominant_size >= 13.5:
        return False
    # Must be indented past normal left margin (~57pt), OR start directly with a relation (`=`, `≅`, `≡`, `≤`, `≥`, `⇒`)
    # at a smaller indent, OR be a short pure-math LHS line ending with `=` (e.g., `I ∘ Ω(k) =`).
    starts_with_rel = txt[0] in ("=", "\u2245", "\u2261", "\u2264", "\u2265", "\u21d2")
    ends_with_rel = txt[-1] in ("=", "\u2245", "\u2261") and len(txt) <= 45
    if line.x0 < (54.0 if ends_with_rel else (62.0 if starts_with_rel else 85.0)):
        return False
    # When checking prose stopwords on a display line, ignore any right-hand side justification comment
    # (which `parse_display_math_line` splits off into `\qquad \text{...}`).
    math_txt = _strip_side_comment_preview(line) if starts_with_rel else txt
    # Detect prose words (2+ lowercase English words excluding known math identifiers)
    raw_words = re.findall(r"[A-Za-z]+", math_txt)
    words_ge4 = [w for w in raw_words if len(w) >= 4 and w not in _DISPLAY_MATH_ID_WHITELIST and not w.isupper()]
    if len(words_ge4) >= 5 or any(w.lower() in _PROSE_STOPWORDS_IN_DISPLAY for w in words_ge4):
        return False
    # Count consecutive & total English prose words (handles short-word clauses like "we use the abbreviation ... for ...")
    prose_run = 0
    max_prose_run = 0
    prose_total = 0
    for w in raw_words:
        wl = w.lower()
        is_prose_w = (
            w not in _DISPLAY_MATH_ID_WHITELIST
            and not w.isupper()
            and (wl in _PROSE_CLAUSE_WORDS or (len(w) >= 4 and w.islower()))
        )
        if is_prose_w:
            prose_run += 1
            prose_total += 1
            if prose_run > max_prose_run:
                max_prose_run = prose_run
        else:
            prose_run = 0
    # Reject prose sentences/parenthetical remarks (unless it's a chained `= ...` continuation with a short tail)
    if not starts_with_rel and (max_prose_run >= 3 or prose_total >= 5):
        return False
    if starts_with_rel and max_prose_run >= 4:
        return False
    # Count math indicators (leading relation `= a`/`= Kx`, symbol glyphs, scripts, operators)
    sym_cnt = sum(1 for it in line.items if it.glyph.is_symbol or it.role != ScriptRole.MAIN or it.glyph.codepoint == 0x02DA)
    op_cnt = sum(1 for ch in math_txt if ch in "=<>+-:")
    return (starts_with_rel or sym_cnt >= 1 or op_cnt >= 2) and len(words_ge4) <= 4


def _extract_underscore_bars(line: VisualLine) -> list[tuple[BBox, list[Glyph]]]:
    """Find contiguous underscore runs (>= 4 underscores) on a VisualLine representing inference rule bars."""
    bars: list[tuple[BBox, list[Glyph]]] = []
    i = 0
    items = line.items
    while i < len(items):
        if items[i].glyph.char == "_":
            j = i
            run: list[Glyph] = []
            while j < len(items) and items[j].glyph.char == "_" and (
                not run or items[j].glyph.bbox.x0 - run[-1].bbox.x1 <= 4.0
            ):
                run.append(items[j].glyph)
                j += 1
            if len(run) >= 4:
                bb = BBox(
                    min(g.bbox.x0 for g in run),
                    min(g.bbox.y0 for g in run),
                    max(g.bbox.x1 for g in run),
                    max(g.bbox.y1 for g in run),
                )
                bars.append((bb, run))
            i = j
        else:
            i += 1
    return bars


def _split_premises_by_gap(items: list[LineGlyph], gap_thr: float = 14.0) -> list[list[LineGlyph]]:
    """Split premise glyphs horizontally into distinct premises separated by wide whitespace gaps."""
    non_space = [it for it in items if it.glyph.char.strip()]
    if not non_space:
        return []
    groups: list[list[LineGlyph]] = [[non_space[0]]]
    for it in non_space[1:]:
        prev_x1 = groups[-1][-1].glyph.bbox.x1
        if it.glyph.bbox.x0 - prev_x1 >= gap_thr:
            groups.append([it])
        else:
            groups[-1].append(it)
    return groups


def _reanchor_label_glyphs(glyphs: list[LineGlyph], shift_thr: float = 2.0) -> list[LineGlyph]:
    """Re-anchor inference-rule label glyphs to their own median baseline so rule names
    vertically centered on underscore bars (`dy = +3`) do not get wrapped in `{}_{(...)}`."""
    non_sp = [it.glyph.baseline_y for it in glyphs if it.glyph.char.strip()]
    if not non_sp:
        return glyphs
    non_sp.sort()
    med_y = non_sp[len(non_sp) // 2]
    out: list[LineGlyph] = []
    for it in glyphs:
        dy = round(it.glyph.baseline_y - med_y, 2)
        if it.glyph.codepoint in (0x02DA, 0x00B0):
            role = ScriptRole.MAIN
        elif dy > shift_thr:
            role = ScriptRole.SUB
        elif dy < -shift_thr:
            role = ScriptRole.SUP
        else:
            role = ScriptRole.MAIN
        out.append(LineGlyph(glyph=it.glyph, role=role, dy_from_baseline=dy))
    return out


def _extract_inference_rules(
    lines: list[VisualLine],
    vector_rule_bars: list[RuleBar],
    profile: BookProfile,
) -> tuple[list[LayoutBlock], set[int]]:
    """Detect and parse inference rule rows (including 2-column rules) from underscore & vector bars."""
    consumed_line_idxs: set[int] = set()
    rule_blocks: list[LayoutBlock] = []

    # Collect all bar bands: each band has (bar_y, [(bar_bbox, bar_glyphs, source_line_idx_or_None)])
    bar_rows: list[tuple[float, list[tuple[BBox, list[Glyph], int | None]]]] = []

    for idx, ln in enumerate(lines):
        ubars = _extract_underscore_bars(ln)
        if ubars:
            bar_rows.append((ln.baseline_y, [(bb, gs, idx) for bb, gs in ubars]))

    for rb in vector_rule_bars:
        # Merge into existing bar_row if within 6pt vertically, else create new row
        placed = False
        for by, entries in bar_rows:
            if abs(rb.bbox.cy - by) <= 6.0:
                entries.append((rb.bbox, [], None))
                placed = True
                break
        if not placed:
            bar_rows.append((rb.bbox.cy, [(rb.bbox, [], None)]))

    bar_rows.sort(key=lambda t: t[0])

    # Track upper rules by their conclusion line index so stacked 2-story / 3-story
    # proof trees (Chapters 5.5 and 8.4) compose into nested \inferrule trees!
    conc_line_to_upper: dict[int, list[tuple[BBox, InferenceRuleNode, LayoutBlock]]] = {}

    for bar_y, entries in bar_rows:
        entries.sort(key=lambda e: e[0].x0)
        # Find nearest visual line directly above bar_y (within 28pt) and directly below (within 32pt)
        # whose non-whitespace glyphs horizontally overlap at least one bar in `entries`!
        # This prevents off-to-the-side rule-label lines like `(weakening)` or `(\to, l)` from being
        # mistaken for the conclusion line!
        above_idx: int | None = None
        below_idx: int | None = None
        best_above_d = 999.0
        best_below_d = 999.0

        def _overlaps_any_bar(ln: VisualLine) -> bool:
            # Require at least 2 non-space glyphs (or all non-space glyphs if 1-char line) inside
            # the actual bar span `[bb.x0 - 2, bb.x1 + 2]` so off-side rule labels like `(\to, r)`
            # whose closing `)` grazes `bb.x0 - 8` are never mistaken for the conclusion!
            non_sp = [it for it in ln.items if it.glyph.char.strip()]
            if not non_sp:
                return False
            hits = sum(
                1
                for it in non_sp
                if any(bb.x0 - 2.0 <= it.glyph.bbox.cx <= bb.x1 + 2.0 for bb, _gs, _li in entries)
            )
            return hits >= min(2, len(non_sp))

        bar_line_idxs = {e[2] for e in entries if e[2] is not None}
        for idx, ln in enumerate(lines):
            if idx in bar_line_idxs:
                continue
            dy = bar_y - ln.baseline_y
            if 4.0 <= dy <= 28.0 and dy < best_above_d:
                if (idx not in consumed_line_idxs or idx in conc_line_to_upper) and _overlaps_any_bar(ln):
                    best_above_d = dy
                    above_idx = idx
            dy_below = ln.baseline_y - bar_y
            if 4.5 <= dy_below <= 32.0 and dy_below < best_below_d:
                if idx not in consumed_line_idxs and _overlaps_any_bar(ln):
                    best_below_d = dy_below
                    below_idx = idx

        if above_idx is None or below_idx is None:
            continue

        above_line = lines[above_idx]
        below_line = lines[below_idx]
        # Find any standalone off-side label line sitting vertically between bar_y-5 and bar_y+12
        # (e.g. Ch 8 `(weakening)`, `(\to, l)` or Ch 4 `(exc, r) where ...`) that does not overlap any bar
        extra_label_idxs: list[int] = []
        for idx, ln in enumerate(lines):
            if idx in bar_line_idxs or idx in (above_idx, below_idx) or idx in consumed_line_idxs:
                continue
            if -5.0 <= (ln.baseline_y - bar_y) <= 12.0 and not _overlaps_any_bar(ln):
                extra_label_idxs.append(idx)

        bar_bounds: list[tuple[float, float]] = []
        for bi, (bb, _gs, _lidx) in enumerate(entries):
            left_lim = (entries[bi - 1][0].x1 + 10.0) if bi > 0 else 0.0
            right_lim = (entries[bi + 1][0].x0 - 10.0) if bi + 1 < len(entries) else 600.0
            bar_bounds.append((left_lim, right_lim))

        bar_line = lines[next(iter(bar_line_idxs))] if bar_line_idxs else None
        parsed_rules: list[InferenceRuleNode] = []
        parsed_rule_boxes: list[BBox] = []
        leading_axioms: list[tuple[float, MathNode]] = []
        absorbed_upper_blocks: set[int] = set()
        row_bb = entries[0][0]
        upper_entries = conc_line_to_upper.get(above_idx, [])

        # Horizontal pad around bar for premise/conclusion capture: tight enough (`16pt`) on multi-bar
        # or nested proof trees to prevent left-premise bleed, wider (`55pt` right / `24pt` left) on
        # top-level single-bar rules (like `(cut)` on p. 89) whose premise overhangs the bar!
        is_top_single = len(entries) == 1 and not upper_entries
        horiz_pad_lo = 24.0 if is_top_single else 16.0
        horiz_pad_hi = 55.0 if is_top_single else 16.0

        for bi, ((bb, bar_glyphs, _lidx), (x_left, x_right)) in enumerate(zip(entries, bar_bounds)):
            row_bb = row_bb.union(bb)
            span_lo = max(x_left, bb.x0 - horiz_pad_lo)
            span_hi = min(x_right, bb.x1 + horiz_pad_hi)

            conc_items = [
                it for it in below_line.items if span_lo <= it.glyph.bbox.cx <= span_hi
            ]
            # Check if any upper rules' conclusions sit above this bar!
            matched_uppers: list[tuple[BBox, InferenceRuleNode, LayoutBlock]] = [
                u for u in upper_entries if u[0].x1 >= span_lo and u[0].x0 <= span_hi
            ]
            prem_items = [
                it
                for it in above_line.items
                if span_lo <= it.glyph.bbox.cx <= span_hi
                and not any(u[0].x0 - 4.0 <= it.glyph.bbox.cx <= u[0].x1 + 4.0 for u in matched_uppers)
            ]
            if not conc_items and not prem_items and not matched_uppers:
                continue

            name_str: str | None = None
            side_str: str | None = None
            name_glyphs: list[LineGlyph] = []
            side_glyphs: list[LineGlyph] = []
            # Collect label glyphs from the bar line itself AND any off-side label lines
            label_sources: list[VisualLine] = []
            if bar_line is not None:
                label_sources.append(bar_line)
            for lidx in extra_label_idxs:
                label_sources.append(lines[lidx])
            for src_ln in label_sources:
                for it in src_ln.items:
                    if it.glyph in bar_glyphs:
                        continue
                    cx = it.glyph.bbox.cx
                    if x_left <= cx < bb.x0 - 2.0:
                        name_glyphs.append(it)
                    elif bb.x1 + 2.0 < cx <= x_right:
                        # For multi-bar rows, only assign right-side glyphs if no next bar claims them as its name
                        if bi + 1 < len(entries) and cx >= entries[bi + 1][0].x0 - 95.0:
                            continue
                        side_glyphs.append(it)

            # Split `name_glyphs` on large horizontal gaps (>= 24pt) so an independent axiom on the same line
            # (e.g. `(1, r) |- 1    (1, l) _____`) is emitted cleanly alongside rather than swallowed as a rule name!
            if name_glyphs:
                name_groups = _split_premises_by_gap(name_glyphs, gap_thr=24.0)
                if len(name_groups) >= 2:
                    # Check if the rightmost group is the rule name `(1, l)` and earlier group(s) contain `|-`
                    earlier = [it for grp in name_groups[:-1] for it in grp]
                    earlier_txt = "".join(it.glyph.char for it in earlier)
                    if "|" in earlier_txt or "\u22a2" in earlier_txt or "\u22a5" in earlier_txt:
                        ax_reanchored = _reanchor_label_glyphs(earlier)
                        ax_node = parse_display_math_line(
                            VisualLine(above_line.page, bar_y, bb, ax_reanchored), profile
                        )
                        leading_axioms.append((earlier[0].glyph.bbox.x0, ax_node))
                        name_glyphs = name_groups[-1]
                name_txt_raw = "".join(it.glyph.char for it in name_glyphs).strip()
                if name_txt_raw.lower() == "and":
                    for it in name_glyphs:
                        it.glyph.mark(Disposition.EXCLUDED, "inference_conjunction_and")
                    name_glyphs = []
            if side_glyphs:
                side_groups = _split_premises_by_gap(side_glyphs, gap_thr=24.0)
                if len(side_groups) >= 2:
                    all_side_txt = "".join(it.glyph.char for it in side_glyphs)
                    if "|" in all_side_txt or "\u22a5" in all_side_txt:
                        ax_reanchored = _reanchor_label_glyphs(side_glyphs)
                        ax_node = parse_display_math_line(
                            VisualLine(above_line.page, bar_y, bb, ax_reanchored), profile
                        )
                        leading_axioms.append((side_glyphs[0].glyph.bbox.x0, ax_node))
                        side_glyphs = []

            if name_glyphs:
                name_reanchored = _reanchor_label_glyphs(name_glyphs)
                name_node = parse_display_math_line(
                    VisualLine(above_line.page, bar_y, bb, name_reanchored), profile
                )
                name_str = serialize_math_node(name_node).strip()
            if side_glyphs:
                side_reanchored = _reanchor_label_glyphs(side_glyphs)
                s_segs, _ = parse_mixed_line(
                    VisualLine(above_line.page, bar_y, bb, side_reanchored), profile
                )
                side_str = serialize_mixed_segments(s_segs).strip()

            for g in bar_glyphs:
                g.mark(Disposition.COMBINED, "inference_rule_bar")

            prem_slices = _split_premises_by_gap(prem_items, gap_thr=9.5)
            for it in prem_items + conc_items:
                if not it.glyph.char.strip():
                    it.glyph.mark(Disposition.EXCLUDED, "inference_whitespace")

            rule = parse_inference_rule_block(
                premise_slices=prem_slices,
                conclusion_slice=conc_items,
                profile=profile,
                name_text=name_str,
                side_text=side_str,
            )
            if matched_uppers:
                # Merge upper InferenceRuleNodes with any standalone premise nodes in left-to-right order
                ordered_prems: list[tuple[float, MathNode]] = [(u[0].x0, u[1]) for u in matched_uppers]
                for p_sl, p_nd in zip(prem_slices, rule.premises):
                    ordered_prems.append((p_sl[0].glyph.bbox.x0, p_nd))
                ordered_prems.sort(key=lambda t: t[0])
                rule.premises = [nd for _x, nd in ordered_prems]
                for u_bb, _u_rule, u_blk in matched_uppers:
                    row_bb = row_bb.union(u_bb)
                    absorbed_upper_blocks.add(id(u_blk))

            parsed_rules.append(rule)
            parsed_rule_boxes.append(bb)

        if parsed_rules:
            # Remove upper LayoutBlocks that were nested inside this lower proof tree
            if absorbed_upper_blocks:
                rule_blocks = [rb for rb in rule_blocks if id(rb) not in absorbed_upper_blocks]
            consumed_line_idxs.add(above_idx)
            consumed_line_idxs.add(below_idx)
            consumed_line_idxs.update(bar_line_idxs)
            consumed_line_idxs.update(extra_label_idxs)
            for cidx in (above_idx, below_idx, *bar_line_idxs, *extra_label_idxs):
                for it in lines[cidx].items:
                    if it.glyph.disposition == Disposition.PENDING:
                        if not it.glyph.char.strip():
                            it.glyph.mark(Disposition.EXCLUDED, "inference_row_whitespace")
                        else:
                            it.glyph.mark(Disposition.EMITTED, "inference_row_extra")

            row_bb = row_bb.union(above_line.bbox).union(below_line.bbox)
            all_row_items: list[tuple[float, str]] = [
                (r_bb.x0, serialize_math_node(r)) for r_bb, r in zip(parsed_rule_boxes, parsed_rules)
            ]
            for ax_x, ax_nd in leading_axioms:
                all_row_items.append((ax_x, serialize_math_node(ax_nd)))
            all_row_items.sort(key=lambda t: t[0])
            latex_rules = r" \qquad ".join(s for _x, s in all_row_items if s)
            new_blk = LayoutBlock(
                kind="inference_rule",
                page=above_line.page,
                y0=row_bb.y0,
                y1=row_bb.y1,
                bbox=row_bb,
                latex=f"\\[\n{latex_rules}\n\\]",
                inference_rules=parsed_rules,
            )
            rule_blocks.append(new_blk)
            for r_bb, r_node in zip(parsed_rule_boxes, parsed_rules):
                conc_line_to_upper.setdefault(below_idx, []).append((r_bb, r_node, new_blk))

    return rule_blocks, consumed_line_idxs


def _extract_table_block(
    lines: list[VisualLine],
    table_spec: dict[str, Any],
    profile: BookProfile,
) -> tuple[LayoutBlock | None, set[int]]:
    """Extract a multi-column tab-aligned table (e.g., CAM transition table on page 226)."""
    y_min = float(table_spec.get("y_min", 68.0))
    y_max = float(table_spec.get("y_max", 450.0))
    consumed: set[int] = set()
    table_lines: list[tuple[int, VisualLine]] = []
    for idx, ln in enumerate(lines):
        if y_min <= ln.baseline_y <= y_max:
            table_lines.append((idx, ln))
            consumed.add(idx)

    if len(table_lines) < 3:
        return None, set()

    # Determine column x-starts from the header line containing the most tab-separated cells
    def split_cells(ln: VisualLine, gap_thr: float = 12.0) -> list[list[LineGlyph]]:
        non_sp = [it for it in ln.items if it.glyph.char.strip()]
        if not non_sp:
            return []
        cells: list[list[LineGlyph]] = [[non_sp[0]]]
        for it in non_sp[1:]:
            if it.glyph.bbox.x0 - cells[-1][-1].glyph.bbox.x1 >= gap_thr:
                cells.append([it])
            else:
                cells[-1].append(it)
        return cells

    cell_mode = str(table_spec.get("cell_mode", "math"))
    header_keywords = set(table_spec.get("column_headers", ["Environment", "Code", "Stack"]))

    # Find the header or row line with the maximum tab-separated columns to anchor column x-starts
    anchor_cells: list[list[LineGlyph]] = []
    for _idx, ln in table_lines:
        if ln.stripped_text.upper().startswith("BEFORE") and "AFTER" in ln.stripped_text.upper():
            continue
        cs = split_cells(ln, gap_thr=14.0)
        if len(cs) > len(anchor_cells):
            anchor_cells = cs
    ncols = max(1, len(anchor_cells))
    col_starts = [c[0].glyph.bbox.x0 for c in anchor_cells]

    rows: list[list[str]] = []
    full_bb = table_lines[0][1].bbox
    for _idx, ln in table_lines:
        full_bb = full_bb.union(ln.bbox)
        txt = ln.stripped_text
        # Special top super-header line (`BEFORE   AFTER`)
        if txt.upper().startswith("BEFORE") and "AFTER" in txt.upper():
            for it in ln.items:
                it.glyph.mark(Disposition.EMITTED, "table_superheader")
            continue
        col_buckets: list[list[LineGlyph]] = [[] for _ in range(ncols)]
        for it in ln.items:
            if not it.glyph.char.strip():
                if cell_mode != "prose":
                    it.glyph.mark(Disposition.EXCLUDED, "table_whitespace")
                    continue
                # In prose tables, keep interior spaces inside their column cell
                cx = it.glyph.bbox.x0
                col_i = 0
                for ci in range(ncols):
                    if cx >= col_starts[ci] - 12.0:
                        col_i = ci
                if col_buckets[col_i]:
                    col_buckets[col_i].append(it)
                else:
                    it.glyph.mark(Disposition.EXCLUDED, "table_whitespace")
                continue
            cx = it.glyph.bbox.x0
            # Assign to rightmost column whose start <= cx + 12
            col_i = 0
            for ci in range(ncols):
                if cx >= col_starts[ci] - 12.0:
                    col_i = ci
            col_buckets[col_i].append(it)
        for bucket in col_buckets:
            while bucket and not bucket[-1].glyph.char.strip():
                bucket.pop().glyph.mark(Disposition.EXCLUDED, "table_whitespace")
        row_strs: list[str] = []
        is_header_row = ln.is_mostly_bold or any(w in txt for w in header_keywords)
        for bucket in col_buckets:
            if not bucket:
                row_strs.append("")
                continue
            sub_ln = VisualLine(ln.page, ln.baseline_y, ln.bbox, bucket)
            if is_header_row:
                for it in bucket:
                    it.glyph.mark(Disposition.EMITTED, "table_header")
                from pdf2latex.fonts import escape_latex_text

                row_strs.append(r"\textbf{" + escape_latex_text(sub_ln.stripped_text) + "}")
            elif cell_mode == "prose":
                segs, _ = parse_mixed_line(sub_ln, profile)
                row_strs.append(serialize_mixed_segments(segs).strip())
            else:
                node = parse_display_math_line(sub_ln, profile)
                row_strs.append(f"${serialize_math_node(node).strip()}$")
        rows.append(row_strs)

    col_spec = "lll|lll" if ncols == 6 else ("l" * ncols)
    tex_lines = [
        r"\begin{center}",
        f"\\begin{{tabular}}{{{col_spec}}}",
        r"\toprule",
    ]
    if ncols == 6:
        tex_lines.append(r"\multicolumn{3}{c|}{\textbf{BEFORE}} & \multicolumn{3}{c}{\textbf{AFTER}} \\")
        tex_lines.append(r"\midrule")
    for ri, r in enumerate(rows):
        tex_lines.append(" & ".join(r) + r" \\")
        if ri == 0:
            tex_lines.append(r"\midrule")
    tex_lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{center}"])

    return (
        LayoutBlock(
            kind="table",
            page=table_lines[0][1].page,
            y0=full_bb.y0,
            y1=full_bb.y1,
            bbox=full_bb,
            latex="\n".join(tex_lines),
            table_rows=rows,
        ),
        consumed,
    )


def analyze_page_layout(
    page_ir: PageIR,
    profile: BookProfile,
    pdf_doc: Any | None = None,
) -> PageLayout:
    """Analyze a single PageIR into ordered semantic LayoutBlocks."""
    overbraces, vector_rule_bars = classify_page_primitives(page_ir, profile)
    body_glyphs = _strip_header_footer(page_ir, profile)

    # Extract vector commutative diagrams first (they mark their glyphs COMBINED)
    vec_diagrams = parse_vector_diagrams(page_ir)
    consumed_by_diagrams = set()
    for d in vec_diagrams:
        consumed_by_diagrams.update(d.consumed_glyph_ids)

    remaining_glyphs = [
        g for g in body_glyphs if g.glyph_id not in consumed_by_diagrams and g.disposition == Disposition.PENDING
    ]
    lines = build_visual_lines(remaining_glyphs, page_ir.page, profile)

    blocks: list[LayoutBlock] = []

    # Add vector diagrams as LayoutBlocks
    for d in vec_diagrams:
        blocks.append(
            LayoutBlock(
                kind="vector_diagram",
                page=page_ir.page,
                y0=d.bbox.y0,
                y1=d.bbox.y1,
                bbox=d.bbox,
                latex=d.tikzcd_code,
                diagram=d,
            )
        )

    # Reconstruct embedded 1-bit raster diagrams deterministically into editable tikz-cd
    # when pdf_doc is available; fall back to local vector PDF only if reconstruction fails confidence gate.
    for img in page_ir.images:
        raster_res: RasterDiagramResult | None = None
        if pdf_doc is not None:
            raster_res = parse_raster_diagram(pdf_doc, img)
        if raster_res is not None and raster_res.success:
            joined = "\n\\qquad\n".join(raster_res.tikzcd_blocks)
            blocks.append(
                LayoutBlock(
                    kind="raster_diagram",
                    page=page_ir.page,
                    y0=img.bbox.y0,
                    y1=img.bbox.y1,
                    bbox=img.bbox,
                    latex="\\[\n" + joined + "\n\\]",
                    image=img,
                    meta={
                        "diagram_count": raster_res.diagram_count,
                        "node_count": raster_res.node_count,
                        "edge_count": raster_res.edge_count,
                    },
                )
            )
        else:
            blocks.append(
                LayoutBlock(
                    kind="diagram_fallback",
                    page=page_ir.page,
                    y0=img.bbox.y0,
                    y1=img.bbox.y1,
                    bbox=img.bbox,
                    image=img,
                    meta={"fallback_reason": raster_res.reason if raster_res else "no_pdf_doc"},
                )
            )

    consumed_line_idxs: set[int] = set()

    # Handle declared table pages (e.g., page 226 CAM table)
    if page_ir.page in profile.table_specs:
        tbl_block, tbl_idxs = _extract_table_block(lines, profile.table_specs[page_ir.page], profile)
        if tbl_block is not None:
            blocks.append(tbl_block)
            consumed_line_idxs.update(tbl_idxs)

    # Handle overbrace equations (e.g., page 85)
    if overbraces:
        # Group overbraces by brace_y (within 10pt)
        ob_y = overbraces[0].brace_y
        # Label line sits just above ob_y (baseline within 2..14pt above ob_y)
        # Equation line sits just below ob_y (baseline within 4..26pt below ob_y)
        lbl_idx = None
        eq_idx = None
        for idx, ln in enumerate(lines):
            if idx in consumed_line_idxs:
                continue
            if 1.0 <= ob_y - ln.baseline_y <= 14.0 and len(ln.stripped_text) <= 12:
                lbl_idx = idx
            elif 4.0 <= ln.baseline_y - ob_y <= 28.0:
                eq_idx = idx
        if eq_idx is not None:
            ob_labels: dict[int, MathNode] = {}
            if lbl_idx is not None:
                lbl_ln = lines[lbl_idx]
                for ob_i, ob in enumerate(overbraces):
                    lbl_items = [
                        it
                        for it in lbl_ln.items
                        if ob.span_x0 - 8.0 <= it.glyph.bbox.cx <= ob.span_x1 + 8.0
                    ]
                    if lbl_items:
                        ob_labels[ob_i] = parse_display_math_line(
                            VisualLine(page_ir.page, lbl_ln.baseline_y, lbl_ln.bbox, lbl_items),
                            profile,
                        )
                for it in lbl_ln.items:
                    if it.glyph.disposition == Disposition.PENDING:
                        it.glyph.mark(Disposition.EXCLUDED, "overbrace_label_whitespace")
                consumed_line_idxs.add(lbl_idx)
            eq_ln = lines[eq_idx]
            eq_node = parse_display_math_line(eq_ln, profile, overbraces=overbraces, overbrace_labels=ob_labels)
            eq_bb = eq_ln.bbox
            for ob in overbraces:
                eq_bb = eq_bb.union(ob.bbox)
            blocks.append(
                LayoutBlock(
                    kind="display_math",
                    page=page_ir.page,
                    y0=eq_bb.y0,
                    y1=eq_bb.y1,
                    bbox=eq_bb,
                    latex="\\[\n" + serialize_math_node(eq_node) + "\n\\]",
                )
            )
            consumed_line_idxs.add(eq_idx)

    # Extract inference rule blocks
    inf_blocks, inf_idxs = _extract_inference_rules(lines, vector_rule_bars, profile)
    blocks.extend(inf_blocks)
    consumed_line_idxs.update(inf_idxs)

    # Process remaining lines in top-to-bottom order
    is_bib_page = page_ir.page >= profile.bibliography_start_page
    first_txt = lines[0].stripped_text if lines else ""
    is_toc_page = page_ir.page in (5, 6, 7) and not _CHAPTER_RE.match(first_txt)
    is_title_page = page_ir.page == 1 and not any(_CHAPTER_RE.match(ln.stripped_text) for ln in lines[:4])

    i = 0
    while i < len(lines):
        if i in consumed_line_idxs:
            i += 1
            continue
        ln = lines[i]
        txt = ln.stripped_text
        if not txt:
            for it in ln.items:
                it.glyph.mark(Disposition.EXCLUDED, "blank_line_whitespace")
            i += 1
            continue

        # TOC pages (pp. 5-7): emit structured TOC metadata / exclude dot leaders cleanly
        if is_toc_page:
            for it in ln.items:
                if it.glyph.char == ".":
                    it.glyph.mark(Disposition.EXCLUDED, "toc_dot_leader")
                else:
                    it.glyph.mark(Disposition.EXCLUDED, "toc_page_generated_by_latex")
            i += 1
            continue

        # Title page (p. 1 of the book): pure typography, never math-tokenized
        if is_title_page:
            from pdf2latex.fonts import escape_latex_text

            for it in ln.items:
                it.glyph.mark(Disposition.EMITTED, "title_page_text")
            clean_txt = re.sub(r"  +", " ", txt)
            esc = escape_latex_text(clean_txt)
            if ln.is_mostly_italic:
                esc = f"\\textit{{{esc}}}"
            blocks.append(
                LayoutBlock(
                    kind="title_line",
                    page=1,
                    y0=ln.bbox.y0,
                    y1=ln.bbox.y1,
                    bbox=ln.bbox,
                    latex=esc,
                    raw_text=txt,
                    meta={"size": ln.dominant_size, "font": ln.dominant_font},
                )
            )
            i += 1
            continue

        # Chapter heading (`Chapter N` followed by title lines)
        m_chap = _CHAPTER_RE.match(txt)
        if m_chap and ln.dominant_size >= 13.5:
            chap_num = int(m_chap.group(1))
            for it in ln.items:
                it.glyph.mark(Disposition.EMITTED, "chapter_number")
            title_parts: list[str] = []
            end_bb = ln.bbox
            j = i + 1
            while j < len(lines) and j not in consumed_line_idxs:
                nxt = lines[j]
                if nxt.dominant_size >= 13.5 and nxt.baseline_y - end_bb.y1 <= 65.0 and not _SECTION_RE.match(nxt.stripped_text):
                    title_parts.append(_serialize_heading_title(nxt, 0, profile))
                    end_bb = end_bb.union(nxt.bbox)
                    j += 1
                else:
                    break
            blocks.append(
                LayoutBlock(
                    kind="chapter_heading",
                    page=page_ir.page,
                    y0=ln.bbox.y0,
                    y1=end_bb.y1,
                    bbox=end_bb,
                    latex=" ".join(title_parts).strip(),
                    raw_text=" ".join(title_parts).strip(),
                    meta={"number": chap_num},
                )
            )
            i = j
            continue

        # Frontmatter / Bibliography top headings (`INTRODUCTION`, `BIBLIOGRAPHY`, `Appendix`)
        if ln.dominant_size >= 13.5 and txt in ("INTRODUCTION", "BIBLIOGRAPHY", "Appendix"):
            for it in ln.items:
                it.glyph.mark(Disposition.EMITTED, "major_heading")
            blocks.append(
                LayoutBlock(
                    kind="major_heading",
                    page=page_ir.page,
                    y0=ln.bbox.y0,
                    y1=ln.bbox.y1,
                    bbox=ln.bbox,
                    latex=txt.title(),
                    raw_text=txt,
                )
            )
            i += 1
            continue

        # Subsection heading (`2.4.1 Scott Domains` in 14pt bold, OR 12pt all-bold standalone subsections like `8.3.1 Logical Alphabet`)
        m_sub = _SUBSECTION_RE.match(txt)
        is_all_bold = bool(ln.items) and all(it.glyph.is_bold for it in ln.items if it.glyph.char.isalpha())
        is_12pt_subsection = (
            m_sub is not None
            and is_all_bold
            and ln.x0 <= 68.0
            and len(txt) <= 50
            and not txt.endswith(".")
            and not _NUMBERED_THEOREM_RE.match(txt)
            and not _NAMED_THEOREM_RE.match(txt)
        )
        if m_sub and ((ln.dominant_size >= 13.5 and ln.is_mostly_bold) or is_12pt_subsection):
            num = m_sub.group(1)
            prefix_len = len(txt) - len(m_sub.group(2).lstrip())
            title_s = _serialize_heading_title(ln, prefix_len, profile)
            # Clean `W.F.Formulae` -> `W.F. Formulae`
            title_s = re.sub(r"([A-Z]\.)([A-Z][a-z])", r"\1 \2", title_s)
            blocks.append(
                LayoutBlock(
                    kind="subsection_heading",
                    page=page_ir.page,
                    y0=ln.bbox.y0,
                    y1=ln.bbox.y1,
                    bbox=ln.bbox,
                    latex=title_s,
                    raw_text=m_sub.group(2).strip(),
                    meta={"number": num},
                )
            )
            i += 1
            continue

        # Section heading (`1.1 Category: Definition and Examples`)
        m_sec = _SECTION_RE.match(txt)
        if m_sec and ln.dominant_size >= 13.5 and ln.is_mostly_bold:
            num = m_sec.group(1)
            prefix_len = len(txt) - len(m_sec.group(2).lstrip())
            title_s = _serialize_heading_title(ln, prefix_len, profile)
            blocks.append(
                LayoutBlock(
                    kind="section_heading",
                    page=page_ir.page,
                    y0=ln.bbox.y0,
                    y1=ln.bbox.y1,
                    bbox=ln.bbox,
                    latex=title_s,
                    raw_text=m_sec.group(2).strip(),
                    meta={"number": num},
                )
            )
            i += 1
            continue

        # Sub-part heading inside Ch. 9.6 (`Part 1: Provable isomorphisms of types`)
        if re.match(r"^Part\s+\d+:", txt) and ln.is_mostly_bold:
            segs, _ = parse_mixed_line(ln, profile)
            blocks.append(
                LayoutBlock(
                    kind="subsection_heading",
                    page=page_ir.page,
                    y0=ln.bbox.y0,
                    y1=ln.bbox.y1,
                    bbox=ln.bbox,
                    latex=_unwrap_outer_textbf(serialize_mixed_segments(segs).strip()),
                    raw_text=txt,
                )
            )
            i += 1
            continue

        # Bibliography entries on pages 290-300: each entry starts with an author + [YYYY]
        # and is separated from the next entry by vertical whitespace (> 19pt) or a new [YYYY] line.
        if is_bib_page:
            entry_lines = [ln]
            j = i + 1
            while j < len(lines) and j not in consumed_line_idxs:
                nxt = lines[j]
                gap = nxt.baseline_y - entry_lines[-1].baseline_y
                has_year = bool(re.search(r"\[\d{4}[a-z]?\]", nxt.stripped_text))
                if not has_year and gap <= 19.5:
                    entry_lines.append(nxt)
                    j += 1
                else:
                    break
            parts = []
            bb = entry_lines[0].bbox
            for el in entry_lines:
                bb = bb.union(el.bbox)
                parts.append(_serialize_bib_line(el, profile))
            blocks.append(
                LayoutBlock(
                    kind="bib_entry",
                    page=page_ir.page,
                    y0=bb.y0,
                    y1=bb.y1,
                    bbox=bb,
                    latex=" ".join(parts),
                    raw_text=" ".join(el.stripped_text for el in entry_lines),
                )
            )
            i = j
            continue

        # Displayed math line(s)
        if _is_display_math_line(ln):
            eq_lines = [ln]
            j = i + 1
            while (
                j < len(lines)
                and j not in consumed_line_idxs
                and lines[j].baseline_y - eq_lines[-1].baseline_y <= 28.0
                and _is_display_math_line(lines[j])
            ):
                eq_lines.append(lines[j])
                j += 1
            bb = eq_lines[0].bbox
            eq_tex_lines: list[str] = []
            has_qed = False
            for el in eq_lines:
                bb = bb.union(el.bbox)
                # Check QED diamond
                qed_items = [it for it in el.items if map_glyph(it.glyph).kind == MappedKind.QED]
                if qed_items:
                    has_qed = True
                    for q in qed_items:
                        q.glyph.mark(Disposition.EMITTED, "qed_marker")
                    clean_items = [it for it in el.items if map_glyph(it.glyph).kind != MappedKind.QED]
                    el = VisualLine(el.page, el.baseline_y, el.bbox, clean_items, el.dominant_font, el.dominant_size)
                node = parse_display_math_line(el, profile, allow_tag=True)
                s_eq = serialize_math_node(node).strip()
                if s_eq:
                    eq_tex_lines.append(s_eq)
            if not eq_tex_lines:
                # Standalone QED diamond line (e.g. next to a diagram)
                if has_qed:
                    blocks.append(
                        LayoutBlock(
                            kind="qed_only",
                            page=page_ir.page,
                            y0=bb.y0,
                            y1=bb.y1,
                            bbox=bb,
                            latex="",
                            has_qed=True,
                        )
                    )
                i = j
                continue
            if len(eq_tex_lines) == 1:
                tex = "\\[\n" + eq_tex_lines[0] + "\n\\]"
            else:
                tex = "\\begin{gather*}\n" + " \\\\\n".join(eq_tex_lines) + "\n\\end{gather*}"
            blocks.append(
                LayoutBlock(
                    kind="display_math",
                    page=page_ir.page,
                    y0=bb.y0,
                    y1=bb.y1,
                    bbox=bb,
                    latex=tex,
                    has_qed=has_qed,
                )
            )
            i = j
            continue

        # Numbered theorem-like header (`1.1.1 Definition ...`, or missing-chapter-prefix 12pt bold `1.2 Examples`)
        # or named theorem (`2.6.7 Pullback Lemma (PBL) ...`)
        m_thm = _NUMBERED_THEOREM_RE.match(txt) if ln.dominant_size < 13.5 else None
        m_named = _NAMED_THEOREM_RE.match(txt) if not m_thm else None
        if (m_thm or m_named) and ln.items and ln.items[0].glyph.is_bold:
            if m_thm:
                num, env_name, rest_txt = m_thm.group(1), m_thm.group(2), m_thm.group(3)
                thm_title = ""
                # Extract optional bold parenthetical title like `3.5.3 Proposition (Yoneda embedding)`
                m_opt = re.match(r"^\(([^()]{2,50})\)\.?\s*(.*)$", rest_txt)
                if m_opt and ln.is_mostly_bold:
                    thm_title = m_opt.group(1).strip()
                    rest_txt = m_opt.group(2)
            else:
                assert m_named is not None
                num = m_named.group(1)
                adj = m_named.group(2).strip()
                env_name = m_named.group(3)
                abbrev = (m_named.group(4) or "").strip()
                rest_txt = m_named.group(5)
                thm_title = f"{adj} {env_name}" + (f" {abbrev}" if abbrev else "")
            # Strip the leading header prefix glyphs cleanly by character count
            prefix_len = len(txt) - len(rest_txt)
            body_lines, next_i, has_qed, bb = _collect_paragraph_lines(
                lines, i, consumed_line_idxs, profile, allow_italic_continuation=True, stop_on_list=True
            )
            body_tex = _serialize_lines_with_prefix_stripped(body_lines, prefix_len, profile, default_italic=True)
            meta_d: dict[str, Any] = {"number": num, "env": env_name.lower()}
            if thm_title:
                meta_d["title"] = thm_title
            blocks.append(
                LayoutBlock(
                    kind="theorem_start",
                    page=page_ir.page,
                    y0=bb.y0,
                    y1=bb.y1,
                    bbox=bb,
                    latex=body_tex,
                    raw_text=" ".join(bl.stripped_text for bl in body_lines),
                    meta=meta_d,
                    has_qed=has_qed,
                    is_italic_body=body_lines[-1].is_mostly_italic,
                )
            )
            i = next_i
            continue

        # Proof start (`Proof ...` in bold)
        m_prf = _PROOF_RE.match(txt)
        if m_prf and ln.items and ln.items[0].glyph.is_bold:
            prefix_len = len(txt) - len(m_prf.group(1))
            body_lines, next_i, has_qed, bb = _collect_paragraph_lines(
                lines, i, consumed_line_idxs, profile, stop_on_list=True
            )
            body_tex = _serialize_lines_with_prefix_stripped(body_lines, prefix_len, profile, default_italic=False)
            blocks.append(
                LayoutBlock(
                    kind="proof_start",
                    page=page_ir.page,
                    y0=bb.y0,
                    y1=bb.y1,
                    bbox=bb,
                    latex=body_tex,
                    raw_text=" ".join(bl.stripped_text for bl in body_lines),
                    has_qed=has_qed,
                )
            )
            i = next_i
            continue

        # Unnumbered environment start (`Exercise ...`, `Remark ...`, `Examples ...`, `References ...`)
        m_un = _UNNUMBERED_ENV_RE.match(txt)
        if m_un and ln.items and ln.items[0].glyph.is_bold:
            env_name = m_un.group(1)
            prefix_len = len(txt) - len(m_un.group(2))
            body_lines, next_i, has_qed, bb = _collect_paragraph_lines(
                lines, i, consumed_line_idxs, profile, stop_on_list=True
            )
            body_tex = _serialize_lines_with_prefix_stripped(body_lines, prefix_len, profile, default_italic=False)
            blocks.append(
                LayoutBlock(
                    kind="unnumbered_env",
                    page=page_ir.page,
                    y0=bb.y0,
                    y1=bb.y1,
                    bbox=bb,
                    latex=body_tex,
                    raw_text=" ".join(bl.stripped_text for bl in body_lines),
                    meta={"env": env_name.lower(), "title": env_name},
                    has_qed=has_qed,
                )
            )
            i = next_i
            continue

        # List item (`- ...`, `1. ...`, `i. ...`, `ii. ...`)
        prev_ln_for_list = lines[i - 1] if (i > 0 and (i - 1) not in consumed_line_idxs) else None
        m_list = _is_valid_list_item(ln, prev_ln_for_list)
        if m_list:
            marker = m_list.group(1)
            prefix_len = len(txt) - len(m_list.group(2))
            item_lines, next_i, has_qed, bb = _collect_paragraph_lines(lines, i, consumed_line_idxs, profile, stop_on_list=True)
            is_ital = item_lines[0].is_mostly_italic
            body_tex = _serialize_lines_with_prefix_stripped(item_lines, prefix_len, profile, default_italic=is_ital)
            blocks.append(
                LayoutBlock(
                    kind="list_item",
                    page=page_ir.page,
                    y0=bb.y0,
                    y1=bb.y1,
                    bbox=bb,
                    latex=body_tex,
                    raw_text=txt,
                    meta={"marker": marker, "is_italic": is_ital},
                    has_qed=has_qed,
                    is_italic_body=is_ital,
                )
            )
            i = next_i
            continue

        # Prose lead-in + inline LHS=RHS immediately followed by `= RHS2` display continuation
        # (e.g., `Indeed, we have    <f,g>_c' o k = ...` followed by `= <f o k, g o k>_c`)
        nxt_for_split = lines[i + 1] if (i + 1 < len(lines) and (i + 1) not in consumed_line_idxs) else None
        split_pair = _split_leadin_before_continuation_eq(ln, nxt_for_split) if not _is_display_math_line(ln) else None
        if split_pair is not None:
            lead_ln, eq_first_ln, gap_items = split_pair
            for gi in gap_items:
                gi.glyph.mark(Disposition.EXCLUDED, "math_side_comment_gap")
            lead_ital = lead_ln.is_mostly_italic
            lead_tex = _join_lines_to_latex([lead_ln], profile, default_italic=lead_ital)
            blocks.append(
                LayoutBlock(
                    kind="paragraph",
                    page=page_ir.page,
                    y0=lead_ln.bbox.y0,
                    y1=lead_ln.bbox.y1,
                    bbox=lead_ln.bbox,
                    latex=lead_tex,
                    raw_text=lead_ln.stripped_text,
                    is_italic_body=lead_ital,
                    meta={"x0": lead_ln.x0},
                )
            )
            # Collect eq_first_ln + following display math continuation lines into one gather* block
            eq_lines = [eq_first_ln]
            j = i + 1
            while (
                j < len(lines)
                and j not in consumed_line_idxs
                and lines[j].baseline_y - eq_lines[-1].baseline_y <= 28.0
                and _is_display_math_line(lines[j])
            ):
                eq_lines.append(lines[j])
                j += 1
            bb = eq_lines[0].bbox
            eq_tex_lines: list[str] = []
            has_qed = False
            for el in eq_lines:
                bb = bb.union(el.bbox)
                qed_items = [it for it in el.items if map_glyph(it.glyph).kind == MappedKind.QED]
                if qed_items:
                    has_qed = True
                    for q in qed_items:
                        q.glyph.mark(Disposition.EMITTED, "qed_marker")
                    clean_items = [it for it in el.items if map_glyph(it.glyph).kind != MappedKind.QED]
                    el = VisualLine(el.page, el.baseline_y, el.bbox, clean_items, el.dominant_font, el.dominant_size)
                node = parse_display_math_line(el, profile, allow_tag=True)
                s_eq = serialize_math_node(node).strip()
                if s_eq:
                    eq_tex_lines.append(s_eq)
            if eq_tex_lines:
                tex = (
                    "\\[\n" + eq_tex_lines[0] + "\n\\]"
                    if len(eq_tex_lines) == 1
                    else "\\begin{gather*}\n" + " \\\\\n".join(eq_tex_lines) + "\n\\end{gather*}"
                )
                blocks.append(
                    LayoutBlock(
                        kind="display_math",
                        page=page_ir.page,
                        y0=bb.y0 + 0.1,
                        y1=bb.y1,
                        bbox=bb,
                        latex=tex,
                        has_qed=has_qed,
                    )
                )
            i = j
            continue

        # Ordinary paragraph
        para_lines, next_i, has_qed, bb = _collect_paragraph_lines(lines, i, consumed_line_idxs, profile, stop_on_list=True)
        is_ital = para_lines[0].is_mostly_italic and all(pl.is_mostly_italic for pl in para_lines)
        tex = _join_lines_to_latex(para_lines, profile, default_italic=is_ital)
        blocks.append(
            LayoutBlock(
                kind="paragraph",
                page=page_ir.page,
                y0=bb.y0,
                y1=bb.y1,
                bbox=bb,
                latex=tex,
                raw_text=" ".join(pl.stripped_text for pl in para_lines),
                has_qed=has_qed,
                is_italic_body=is_ital,
                meta={"x0": para_lines[0].x0},
            )
        )
        i = next_i

    blocks.sort(key=lambda b: (b.y0, b.bbox.x0))
    return PageLayout(page_ir=page_ir, blocks=blocks, vector_diagrams=vec_diagrams, overbraces=overbraces)


def _serialize_bib_line(line: VisualLine, profile: BookProfile) -> str:
    """Serialize a bibliography line cleanly as styled prose (preserving bold/italic & Symbol glyphs without turning author initials into math)."""
    from pdf2latex.fonts import escape_latex_text

    out: list[str] = []
    i = 0
    items = line.items
    while i < len(items):
        it = items[i]
        g = it.glyph
        m = map_glyph(g)
        if m.kind == MappedKind.EXCLUDED_CONTROL:
            g.mark(Disposition.EXCLUDED, m.reason)
            i += 1
            continue
        if g.is_symbol or m.requires_math or it.role != ScriptRole.MAIN:
            j = i + 1
            sub = [it]
            while j < len(items) and (items[j].glyph.is_symbol or map_glyph(items[j].glyph).requires_math or items[j].role != ScriptRole.MAIN):
                sub.append(items[j])
                j += 1
            node = parse_display_math_line(VisualLine(line.page, line.baseline_y, line.bbox, sub), profile)
            ms = serialize_math_node(node).strip()
            if ms:
                out.append(f"${ms}$")
            i = j
            continue
        # Group contiguous text glyphs with identical bold/italic styling
        bold, ital = g.is_bold, g.is_italic
        j = i
        buf: list[str] = []
        while (
            j < len(items)
            and items[j].role == ScriptRole.MAIN
            and not items[j].glyph.is_symbol
            and not map_glyph(items[j].glyph).requires_math
            and items[j].glyph.is_bold == bold
            and items[j].glyph.is_italic == ital
        ):
            items[j].glyph.mark(Disposition.EMITTED, "bib_text")
            buf.append(items[j].glyph.char)
            j += 1
        raw = "".join(buf)
        lead = " " if raw and raw[0].isspace() else ""
        trail = " " if len(raw) > 1 and raw[-1].isspace() else ""
        core = raw.strip()
        if core:
            esc = escape_latex_text(core)
            if bold and ital:
                esc = f"\\textbf{{\\textit{{{esc}}}}}"
            elif bold:
                esc = f"\\textbf{{{esc}}}"
            elif ital:
                esc = f"\\textit{{{esc}}}"
            out.append(lead + esc + trail)
        elif raw:
            out.append(" ")
        i = j
    return re.sub(r"  +", " ", "".join(out)).strip()


def _serialize_heading_title(line: VisualLine, prefix_chars: int, profile: BookProfile) -> str:
    """Strip leading section number glyphs and serialize heading text cleanly without redundant \\textbf."""
    from pdf2latex.fonts import escape_latex_text

    leading_ws = len(line.raw_text) - len(line.raw_text.lstrip())
    cut = leading_ws + prefix_chars
    for idx, it in enumerate(line.items):
        if idx < cut:
            it.glyph.mark(Disposition.EMITTED, "heading_number_prefix")
    rest = line.items[cut:]
    while rest and not rest[0].glyph.char.strip():
        rest[0].glyph.mark(Disposition.EXCLUDED, "heading_prefix_space")
        rest = rest[1:]
    # Emit heading tokens cleanly: ordinary Times-Bold chars as plain text, Symbol/scripts as inline math
    out: list[str] = []
    i = 0
    while i < len(rest):
        it = rest[i]
        g = it.glyph
        m = map_glyph(g)
        if m.kind == MappedKind.EXCLUDED_CONTROL:
            g.mark(Disposition.EXCLUDED, m.reason)
            i += 1
            continue
        if g.is_symbol or m.requires_math or it.role != ScriptRole.MAIN:
            j = i + 1
            sub_items = [it]
            while j < len(rest) and (rest[j].glyph.is_symbol or map_glyph(rest[j].glyph).requires_math or rest[j].role != ScriptRole.MAIN):
                sub_items.append(rest[j])
                j += 1
            node = parse_display_math_line(VisualLine(line.page, line.baseline_y, line.bbox, sub_items), profile)
            ms = serialize_math_node(node).strip()
            if ms:
                out.append(f"${ms}$")
            i = j
        else:
            g.mark(Disposition.EMITTED, "heading_text")
            out.append(escape_latex_text(g.char))
            i += 1
    return re.sub(r"  +", " ", "".join(out)).strip()


def _unwrap_outer_textbf(s: str) -> str:
    s = s.strip()
    if s.startswith(r"\textbf{") and s.endswith("}"):
        # Verify matching brace closes at the very end
        depth = 0
        for idx, ch in enumerate(s[7:], start=7):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    if idx == len(s) - 1:
                        return s[8:-1].strip()
                    break
    return s


def _first_word_width(line: VisualLine) -> float:
    """Measure horizontal width (pt) of the first whitespace-delimited token on a VisualLine."""
    nonsp = [it for it in line.items if it.glyph.char.strip()]
    if not nonsp:
        return 0.0
    x0 = nonsp[0].glyph.bbox.x0
    x1 = nonsp[0].glyph.bbox.x1
    started = False
    for it in line.items:
        if not started:
            if it.glyph.char.strip():
                started = True
                x0 = it.glyph.bbox.x0
                x1 = it.glyph.bbox.x1
        else:
            if not it.glyph.char.strip():
                break
            x1 = max(x1, it.glyph.bbox.x1)
    return max(0.0, x1 - x0)


_POST_LIST_STARTERS = (
    "Note ", "Then ", "Moreover", "Conversely", "The ", "A ", "As ", "Now ", "Since ",
    "Given ", "What ", "That ", "For ", "However", "Indeed", "Clearly", "Finally",
    "(Note", "where ", "Result:", "Proof", "In ", "We ", "It ", "This ", "These ",
    "An ", "By ", "Here ", "Notice ", "Observe ", "Recall ", "Consider ", "Another ",
)


def _collect_paragraph_lines(
    lines: list[VisualLine],
    start: int,
    consumed: set[int],
    profile: BookProfile,
    *,
    allow_italic_continuation: bool = False,
    stop_on_list: bool = False,
) -> tuple[list[VisualLine], int, bool, BBox]:
    """Group consecutive lines into a single logical paragraph using vertical gaps, indents, and hard returns."""
    group = [lines[start]]
    bb = lines[start].bbox
    is_list_item = bool(_LIST_ITEM_RE.match(lines[start].stripped_text))
    j = start + 1
    while j < len(lines):
        if j in consumed:
            break
        nxt = lines[j]
        ntxt = nxt.stripped_text
        if not ntxt:
            break
        # Stop at headings, theorems, proofs, unnumbered envs, display math, or big vertical gaps
        if nxt.dominant_size >= 13.5:
            break
        nxt_is_bold = bool(nxt.items and nxt.items[0].glyph.is_bold)
        if _CHAPTER_RE.match(ntxt) and nxt_is_bold:
            break
        if _SECTION_RE.match(ntxt) or _SUBSECTION_RE.match(ntxt):
            if nxt_is_bold:
                break
            # Non-bold hierarchical outline items (e.g. `1.1. The left upper sequent...`, `2.1.1. ...`)
            # always carry a trailing period after the number and either are indented or follow a
            # completed sentence; do NOT split wrapped mid-sentence cross-references like `...in \n 8.3.4 ...`
            # or `...definition \n 7.1.6.`.
            prev_t = group[-1].stripped_text
            if re.match(r"^\d+\.\d+(?:\.\d+)?\.\s+", ntxt) and (
                nxt.x0 >= 70.0 or (bool(prev_t) and prev_t[-1] in ".?!:")
            ):
                break
        if (_NUMBERED_THEOREM_RE.match(ntxt) or _NAMED_THEOREM_RE.match(ntxt) or _PROOF_RE.match(ntxt) or _UNNUMBERED_ENV_RE.match(ntxt)) and nxt_is_bold:
            break
        if stop_on_list and _is_valid_list_item(nxt, group[-1]):
            break
        if _is_display_math_line(nxt):
            break
        nxt2 = lines[j + 1] if (j + 1 < len(lines) and (j + 1) not in consumed) else None
        if _split_leadin_before_continuation_eq(nxt, nxt2) is not None:
            break
        if nxt.baseline_y - group[-1].baseline_y > profile.paragraph_gap_threshold:
            # Tall math/subscripts can push a wrapped mid-sentence continuation 1–3pt past the nominal gap
            cur_t = group[-1].stripped_text
            if not (
                nxt.baseline_y - group[-1].baseline_y <= profile.paragraph_gap_threshold + 4.0
                and nxt.x0 < 66.0
                and cur_t
                and cur_t[-1] not in ".?!:"
                and ntxt[0].islower()
            ):
                break
        # Paragraph first-line indent check (Word indents new paragraphs at x0 >= 71pt vs left margin ~57pt)
        if nxt.x0 >= 70.0 and group[-1].x0 < 66.0 and not is_list_item:
            break
        # List-item end detection via explicit Word hard-return geometry:
        # if the current list-item line ended with clause/sentence punctuation well short of the right margin
        # (so the first word of `nxt` would easily have fit on `group[-1]`), AND either `nxt` outdents back
        # toward the body margin or begins a distinct post-list sentence/remark, end the list item here!
        if is_list_item:
            cur_t = group[-1].stripped_text
            fw = _first_word_width(nxt)
            short_line = group[-1].x1 + 12.0 + fw < 490.0
            hard_return = bool(cur_t) and cur_t[-1] in ".;:?!" and short_line
            outdented = group[0].x0 >= 66.0 and nxt.x0 <= group[0].x0 - 4.0
            if hard_return and (outdented or ntxt.startswith(_POST_LIST_STARTERS)):
                break
            if outdented and (short_line or (cur_t and cur_t[-1] in ".;:?!")):
                break
        # Stop if switching sharply from italic theorem statement to upright prose after a sentence end
        if group[-1].is_mostly_italic and not nxt.is_mostly_italic and group[-1].stripped_text.endswith("."):
            if not allow_italic_continuation:
                break
        group.append(nxt)
        bb = bb.union(nxt.bbox)
        j += 1

    has_qed = any(
        map_glyph(it.glyph).kind == MappedKind.QED for ln in group for it in ln.items
    )
    return group, j, has_qed, bb


def _join_lines_to_latex(
    lines: list[VisualLine],
    profile: BookProfile,
    *,
    default_italic: bool = False,
) -> str:
    """Join wrapped VisualLines conservatively (handling end-of-line hyphenation cleanly)."""
    parts: list[str] = []
    for ln in lines:
        segs, _ = parse_mixed_line(ln, profile)
        s = serialize_mixed_segments(segs, default_italic=default_italic).strip()
        if not s:
            continue
        if parts and parts[-1].endswith("-") and s and s[0].islower() and not parts[-1].endswith("--"):
            # Conservative de-hyphenation only for lowercase alphabetic continuation (not `lambda-calculus`)
            prev_word = parts[-1].rsplit(" ", 1)[-1]
            if len(prev_word) >= 4 and prev_word[:-1].isalpha() and not prev_word.lower().startswith(("lambda", "type", "semi", "non", "co", "sub", "pre", "well", "pair")):
                parts[-1] = parts[-1][:-1] + s
                continue
        parts.append(s)
    return " ".join(parts)


def _serialize_lines_with_prefix_stripped(
    lines: list[VisualLine],
    prefix_chars: int,
    profile: BookProfile,
    *,
    default_italic: bool = False,
) -> str:
    """Mark the leading prefix glyphs (e.g. `1.1.1 Definition `) as emitted and serialize the rest."""
    first = lines[0]
    # Advance through first.items until prefix_chars of stripped_text have been consumed
    leading_ws = len(first.raw_text) - len(first.raw_text.lstrip())
    cut = leading_ws + prefix_chars
    for idx, it in enumerate(first.items):
        if idx < cut:
            it.glyph.mark(Disposition.EMITTED, "env_header_prefix")
    rest_items = first.items[cut:]
    # Trim leading spaces from rest_items
    while rest_items and not rest_items[0].glyph.char.strip():
        rest_items[0].glyph.mark(Disposition.EXCLUDED, "env_header_space")
        rest_items = rest_items[1:]
    mod_lines = [
        VisualLine(first.page, first.baseline_y, first.bbox, rest_items, first.dominant_font, first.dominant_size)
    ] + lines[1:]
    return _join_lines_to_latex(mod_lines, profile, default_italic=default_italic)
