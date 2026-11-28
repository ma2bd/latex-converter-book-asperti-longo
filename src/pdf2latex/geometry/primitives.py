"""Classify vector drawings into white backgrounds, underlines, rule bars, overbraces, vector symbols, and diagram paths."""

from __future__ import annotations

from dataclasses import dataclass

from pdf2latex.model import BBox, Glyph, PageIR, VectorPath
from pdf2latex.profile import BookProfile


@dataclass(frozen=True)
class OverbraceRegion:
    """Detected Bezier overbrace over a horizontal span of a displayed equation."""

    page: int
    bbox: BBox
    span_x0: float
    span_x1: float
    brace_y: float


@dataclass(frozen=True)
class RuleBar:
    """Horizontal rule bar for an inference rule (from vector path or underscore run)."""

    page: int
    bbox: BBox
    source: str  # "vector" or "underscores"


def _detect_vector_oplus(page_ir: PageIR) -> list[Glyph]:
    """Detect hand-drawn vector \\oplus symbols (small circle + interior cross) on pages like p. 85."""
    circles: list[VectorPath] = []
    bars: list[VectorPath] = []
    for vp in page_ir.paths:
        if vp.is_white_bg:
            continue
        if (
            vp.ops == ["c", "c", "c", "c"]
            and vp.fill_color is None
            and 4.5 <= vp.bbox.width <= 10.5
            and 4.5 <= vp.bbox.height <= 10.5
        ):
            circles.append(vp)
        elif vp.ops == ["re"] and vp.fill_color is not None and max(vp.bbox.width, vp.bbox.height) <= 10.0:
            bars.append(vp)

    synthetic: list[Glyph] = []
    used_bars: set[str] = set()
    for idx, cpath in enumerate(circles, start=1):
        inner = [
            b
            for b in bars
            if b.path_id not in used_bars and cpath.bbox.intersects(b.bbox, pad=1.5)
        ]
        if len(inner) >= 2:
            cpath.role = "vector_oplus"
            for b in inner:
                b.role = "vector_oplus"
                used_bars.add(b.path_id)
            bb = cpath.bbox
            # Determine baseline relative to nearby glyphs on same line so superscript \oplus stays on the equation's VisualLine
            nearby_g = [
                g for g in page_ir.glyphs
                if g.char.strip()
                and abs(g.baseline_y - bb.y1) <= 12.0
                and abs(g.bbox.cx - bb.cx) <= 25.0
            ]
            if nearby_g:
                # Use the nearest base glyph's baseline minus 3pt if circle sits above its midpoint (superscript S^\oplus)
                nearest = min(nearby_g, key=lambda g: abs(g.bbox.cx - bb.cx))
                baseline_y = round(nearest.baseline_y - 3.0, 2) if (nearest.baseline_y - bb.y1) >= 2.5 else round(nearest.baseline_y, 2)
            else:
                baseline_y = round(bb.y1 + 1.0, 2)
            synthetic.append(
                Glyph(
                    glyph_id=f"p{page_ir.page:03d}_voplus{idx:03d}",
                    page=page_ir.page,
                    char="\u2295",
                    codepoint=0x2295,
                    font="Symbol",
                    size=10.0 if bb.width < 7.0 else 12.0,
                    flags=0,
                    bbox=bb,
                    origin_x=bb.x0,
                    baseline_y=baseline_y,
                    color=0,
                    render_order=100000 + idx,
                )
            )
    return synthetic


def classify_page_primitives(
    page_ir: PageIR, profile: BookProfile
) -> tuple[list[OverbraceRegion], list[RuleBar]]:
    """Classify every VectorPath on page_ir, bind underlines to glyphs, and return overbraces & rule bars."""
    overbraces: list[OverbraceRegion] = []
    rule_bars: list[RuleBar] = []

    # 1. Mark white background rectangles behind bitmap images
    for vp in page_ir.paths:
        if vp.is_white_bg:
            vp.role = "white_bg"

    # 2. Detect vector \oplus (e.g., page 85) and insert synthetic glyphs
    if page_ir.page in profile.overbrace_pages:
        synthetic_oplus = _detect_vector_oplus(page_ir)
        if synthetic_oplus:
            page_ir.glyphs.extend(synthetic_oplus)

    # 3. Detect Bezier overbraces (e.g., page 85)
    for vp in page_ir.paths:
        if vp.role != "unclassified":
            continue
        if (
            vp.ops == ["c", "c"]
            and vp.fill_color is None
            and vp.bbox.width >= 40.0
            and vp.bbox.height <= 8.0
        ):
            vp.role = "overbrace"
            ob = OverbraceRegion(
                page=page_ir.page,
                bbox=vp.bbox,
                span_x0=vp.bbox.x0,
                span_x1=vp.bbox.x1,
                brace_y=vp.bbox.y0,
            )
            overbraces.append(ob)
            # Absorb companion flat horizontal arms & apex strokes of the overbrace
            pad_box = vp.bbox.expanded(4.0, 6.0)
            for other in page_ir.paths:
                if other.role == "unclassified" and pad_box.intersects(other.bbox):
                    if other.bbox.height <= 6.0:
                        other.role = "overbrace_part"

    # 3b. Also detect paired collinear horizontal overbrace arms on declared overbrace pages
    # (e.g., 3rd overbrace on page 85 drawn from two 1pt filled horizontal rects + apex triangles)
    if page_ir.page in profile.overbrace_pages:
        arms = sorted(
            [
                vp
                for vp in page_ir.paths
                if vp.role == "unclassified"
                and vp.ops == ["re"]
                and vp.fill_color is not None
                and vp.bbox.height <= 1.5
                and vp.bbox.width >= 18.0
            ],
            key=lambda p: (round(p.bbox.y0, 1), p.bbox.x0),
        )
        used_arms: set[str] = set()
        for idx_a, a1 in enumerate(arms):
            if a1.path_id in used_arms:
                continue
            for a2 in arms[idx_a + 1 :]:
                if a2.path_id in used_arms:
                    continue
                if abs(a1.bbox.y0 - a2.bbox.y0) <= 2.0 and 4.0 <= (a2.bbox.x0 - a1.bbox.x1) <= 18.0:
                    a1.role = "overbrace"
                    a2.role = "overbrace_part"
                    used_arms.add(a1.path_id)
                    used_arms.add(a2.path_id)
                    full_bb = a1.bbox.union(a2.bbox)
                    overbraces.append(
                        OverbraceRegion(
                            page=page_ir.page,
                            bbox=full_bb,
                            span_x0=full_bb.x0,
                            span_x1=full_bb.x1,
                            brace_y=full_bb.y0,
                        )
                    )
                    pad_box = full_bb.expanded(4.0, 6.0)
                    for other in page_ir.paths:
                        if other.role == "unclassified" and pad_box.intersects(other.bbox) and other.bbox.height <= 6.0:
                            other.role = "overbrace_part"
                    break

    # 4. Classify stroked horizontal lines -> underlines vs inference rule bars
    for vp in page_ir.paths:
        if vp.role != "unclassified":
            continue
        if (
            vp.fill_color is None
            and vp.stroke_color is not None
            and vp.ops == ["l"]
            and vp.bbox.height <= 1.5
            and vp.bbox.width >= 2.0
        ):
            line_y = vp.bbox.cy
            # Find glyphs directly above this horizontal line (baseline within 0.5..5.5pt above)
            above_close = [
                g
                for g in page_ir.glyphs
                if g.char.strip()
                and (g.bbox.x1 > vp.bbox.x0 + 0.5 and g.bbox.x0 < vp.bbox.x1 - 0.5)
                and (0.5 <= (line_y - g.baseline_y) <= 5.5)
            ]
            # Check if there are also glyphs directly BELOW this bar (inference rule conclusion)
            below_close = [
                g
                for g in page_ir.glyphs
                if g.char.strip()
                and (g.bbox.x1 > vp.bbox.x0 - 15.0 and g.bbox.x0 < vp.bbox.x1 + 15.0)
                and (4.0 <= (g.baseline_y - line_y) <= 24.0)
            ]
            # Check for short horizontal stroke immediately to the left of an `o` glyph -> vector `\multimap` (`—o`)
            if not above_close and 6.0 <= vp.bbox.width <= 15.0:
                mm_o = next(
                    (
                        g
                        for g in page_ir.glyphs
                        if g.char == "o"
                        and -2.0 <= (g.bbox.x0 - vp.bbox.x1) <= 2.5
                        and (g.bbox.y0 - 1.5) <= line_y <= (g.bbox.y1 + 1.5)
                    ),
                    None,
                )
                if mm_o is not None:
                    vp.role = "vector_multimap"
                    page_ir.glyphs.append(
                        Glyph(
                            glyph_id=f"p{page_ir.page:03d}_vmm_{vp.path_id}",
                            page=page_ir.page,
                            char="\u2014",
                            codepoint=0x2014,
                            font=mm_o.font,
                            size=mm_o.size,
                            flags=0,
                            bbox=vp.bbox,
                            origin_x=round(mm_o.origin_x - 0.1, 2),
                            baseline_y=mm_o.baseline_y,
                            color=0,
                            render_order=mm_o.render_order - 1,
                        )
                    )
                    continue
            # Check if there is a premise line directly above (6..26pt above)
            above_prem = [
                g
                for g in page_ir.glyphs
                if g.char.strip()
                and (g.bbox.x1 > vp.bbox.x0 - 15.0 and g.bbox.x0 < vp.bbox.x1 + 15.0)
                and (6.0 <= (line_y - g.baseline_y) <= 26.0)
            ]
            # If bar (>= 25pt with premise+conclusion, or >= 40pt with conclusion) and no tight text resting directly on top, it's a rule bar
            if (
                (vp.bbox.width >= 40.0 and below_close and len(above_close) <= 1)
                or (vp.bbox.width >= 25.0 and below_close and above_prem and len(above_close) == 0)
            ):
                vp.role = "rule_bar"
                rule_bars.append(RuleBar(page=page_ir.page, bbox=vp.bbox, source="vector"))
            elif above_close:
                vp.role = "underline"
                for g in above_close:
                    # Ensure horizontal overlap is meaningful (>= 40% of glyph width)
                    ov = min(g.bbox.x1, vp.bbox.x1) - max(g.bbox.x0, vp.bbox.x0)
                    if ov >= max(1.0, 0.35 * g.bbox.width):
                        g.underlined = True
            elif vp.bbox.width >= 40.0:
                vp.role = "rule_bar"
                rule_bars.append(RuleBar(page=page_ir.page, bbox=vp.bbox, source="vector"))
            else:
                vp.role = "underline"

    # 5. Classify remaining filled vector paths on diagram pages into shafts & arrowheads
    is_vec_page = page_ir.page in profile.vector_diagram_pages
    for vp in page_ir.paths:
        if vp.role != "unclassified":
            continue
        if vp.fill_color is not None:
            w, h = vp.bbox.width, vp.bbox.height
            # Thin horizontal/vertical shaft or long diagonal shaft
            if (
                (vp.ops == ["re"] and ((w >= 14.0 and h <= 2.5) or (h >= 14.0 and w <= 2.5)))
                or (max(w, h) >= 16.0 and min(w, h) >= 10.0 and len(vp.ops) >= 4)
            ):
                vp.role = "diagram_shaft"
            elif max(w, h) <= 12.5 and (is_vec_page or len(vp.ops) >= 3):
                vp.role = "diagram_head"

    overbraces.sort(key=lambda o: (o.brace_y, o.span_x0))
    rule_bars.sort(key=lambda r: (r.bbox.y0, r.bbox.x0))
    return overbraces, rule_bars
