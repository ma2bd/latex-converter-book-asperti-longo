"""Visual line reconstruction and geometric sub/superscript classification."""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from enum import Enum

from pdf2latex.model import BBox, Glyph
from pdf2latex.profile import BookProfile


class ScriptRole(str, Enum):
    MAIN = "main"
    SUB = "sub"
    SUP = "sup"


@dataclass
class LineGlyph:
    """A glyph positioned inside a VisualLine with its vertical script role."""

    glyph: Glyph
    role: ScriptRole
    dy_from_baseline: float


@dataclass
class VisualLine:
    """Horizontal visual line of glyphs anchored to a dominant baseline."""

    page: int
    baseline_y: float
    bbox: BBox
    items: list[LineGlyph] = field(default_factory=list)
    dominant_font: str = "Times-Roman"
    dominant_size: float = 12.0

    @property
    def raw_text(self) -> str:
        return "".join(it.glyph.char for it in self.items)

    @property
    def stripped_text(self) -> str:
        return self.raw_text.strip()

    @property
    def x0(self) -> float:
        for it in self.items:
            if it.glyph.char.strip():
                return it.glyph.bbox.x0
        return self.bbox.x0

    @property
    def x1(self) -> float:
        for it in reversed(self.items):
            if it.glyph.char.strip():
                return it.glyph.bbox.x1
        return self.bbox.x1

    @property
    def is_mostly_italic(self) -> bool:
        alpha = [it.glyph for it in self.items if it.glyph.char.isalpha()]
        if not alpha:
            return False
        ital = sum(1 for g in alpha if g.is_italic)
        return ital >= 0.7 * len(alpha)

    @property
    def is_mostly_bold(self) -> bool:
        alpha = [it.glyph for it in self.items if it.glyph.char.isalpha()]
        if not alpha:
            return False
        bold = sum(1 for g in alpha if g.is_bold)
        return bold >= 0.7 * len(alpha)


def _compute_bbox(glyphs: list[Glyph]) -> BBox:
    return BBox(
        x0=min(g.bbox.x0 for g in glyphs),
        y0=min(g.bbox.y0 for g in glyphs),
        x1=max(g.bbox.x1 for g in glyphs),
        y1=max(g.bbox.y1 for g in glyphs),
    )


def build_visual_lines(
    glyphs: list[Glyph],
    page: int,
    profile: BookProfile,
) -> list[VisualLine]:
    """Cluster glyphs into top-to-bottom VisualLines and assign sub/superscript roles."""
    if not glyphs:
        return []

    # Sort deterministically by baseline_y then origin_x then render_order
    # First group glyphs whose baseline_y are within tight vertical proximity (<= 1.0pt)
    # into micro-strips, then merge micro-strips into visual lines.
    sorted_g = sorted(glyphs, key=lambda g: (round(g.baseline_y, 1), g.origin_x, g.render_order))

    strips: list[list[Glyph]] = []
    for g in sorted_g:
        if not strips:
            strips.append([g])
            continue
        cur_y = statistics.median(x.baseline_y for x in strips[-1])
        if abs(g.baseline_y - cur_y) <= 1.1:
            strips[-1].append(g)
        else:
            strips.append([g])

    # Merge adjacent strips belonging to the same visual line (e.g., main line + sub/superscripts)
    # A strip is a script strip of an adjacent main strip if:
    #   - baseline delta <= line_cluster_tolerance (5.5pt)
    #   - AND horizontal overlap or non-overlapping continuation does not indicate two separate lines
    # Notice: in this book, normal line spacing is >= 14.0pt (12pt font), whereas sub/sup shift is ~3.0pt!
    # In tight display/inference areas, line spacing is >= 10.5pt.
    # So 5.5pt cleanly separates distinct lines from sub/superscripts!
    tol = profile.line_cluster_tolerance
    clusters: list[list[Glyph]] = []
    cluster_anchors: list[float] = []

    def strip_weight(s: list[Glyph]) -> int:
        return sum(1 for g in s if g.char.strip())

    def strip_y(s: list[Glyph]) -> float:
        return round(statistics.median(g.baseline_y for g in s), 2)

    _MAIN_ANCHOR_STRONG = frozenset("=")
    _MAIN_ANCHOR_REL = frozenset("⇒≅≡≤≥∀∃⊢λΣΠ")
    _MAIN_ANCHOR_MED = frozenset("→∈⊆⊂∪∩⊗⊕;:+-<>()[]")

    def _glyph_anchor_weight(g: Glyph) -> float:
        w = 2.0 if g.size >= 11.5 else 1.0
        if g.char in _MAIN_ANCHOR_STRONG:
            w += 25.0
        elif g.char in _MAIN_ANCHOR_REL:
            w += 12.0
        elif g.char in _MAIN_ANCHOR_MED:
            w += 3.5
        return w

    def _pick_anchor_bin(cl_glyphs: list[Glyph], fallback_y: float) -> float:
        bins: dict[float, list[Glyph]] = {}
        leftmost_g: Glyph | None = None
        for g in cl_glyphs:
            if not g.char.strip() or g.codepoint in (0x02DA, 0x00B0):
                continue
            if leftmost_g is None or g.bbox.x0 < leftmost_g.bbox.x0:
                leftmost_g = g
            b = round(g.baseline_y * 2.0) / 2.0
            bins.setdefault(b, []).append(g)
        if not bins:
            return fallback_y
        leftmost_bin = round(leftmost_g.baseline_y * 2.0) / 2.0 if leftmost_g is not None else None

        def bin_score(item: tuple[float, list[Glyph]]) -> tuple[float, int, float]:
            by, gs = item
            w = sum(_glyph_anchor_weight(g) for g in gs)
            if leftmost_bin is not None and by == leftmost_bin:
                w += 12.0
            return (w, len(gs), -abs(by - fallback_y))

        best_gs = max(bins.items(), key=bin_score)[1]
        return round(statistics.median(g.baseline_y for g in best_gs), 2)

    for strip in strips:
        sy = strip_y(strip)
        if not clusters:
            clusters.append(list(strip))
            cluster_anchors.append(sy)
            continue

        prev_y = cluster_anchors[-1]
        if abs(sy - prev_y) <= tol:
            clusters[-1].extend(strip)
            cluster_anchors[-1] = _pick_anchor_bin(clusters[-1], prev_y)
        else:
            clusters.append(list(strip))
            cluster_anchors.append(sy)

    shift_thr = profile.script_shift_threshold
    lines: list[VisualLine] = []
    for cl, anchor_y in zip(clusters, cluster_anchors):
        anchor_y = _pick_anchor_bin(cl, anchor_y)

        # Sort glyphs left-to-right deterministically; for stacked sub+sup at same x, sub before sup
        cl_sorted = sorted(cl, key=lambda g: (round(g.origin_x, 1), g.render_order))

        items: list[LineGlyph] = []
        font_counts: dict[str, int] = {}
        size_counts: dict[float, int] = {}
        for g in cl_sorted:
            dy = round(g.baseline_y - anchor_y, 2)
            # MacRoman U+02DA ring above and Symbol U+00B0 degree/circ are often shifted down ~3pt
            # in Word 5.1 purely to vertically center `\circ` — never treat them as subscripts!
            if g.codepoint in (0x02DA, 0x00B0):
                role = ScriptRole.MAIN
            elif dy > shift_thr:
                role = ScriptRole.SUB
            elif dy < -shift_thr:
                role = ScriptRole.SUP
            else:
                role = ScriptRole.MAIN
            items.append(LineGlyph(glyph=g, role=role, dy_from_baseline=dy))
            if g.char.strip():
                font_counts[g.font] = font_counts.get(g.font, 0) + 1
                size_counts[g.size] = size_counts.get(g.size, 0) + 1

        dom_font = max(font_counts.items(), key=lambda kv: kv[1])[0] if font_counts else "Times-Roman"
        dom_size = max(size_counts.items(), key=lambda kv: kv[1])[0] if size_counts else 12.0
        lines.append(
            VisualLine(
                page=page,
                baseline_y=anchor_y,
                bbox=_compute_bbox(cl_sorted),
                items=items,
                dominant_font=dom_font,
                dominant_size=dom_size,
            )
        )

    lines.sort(key=lambda ln: (ln.baseline_y, ln.bbox.x0))
    return lines
