"""Geometric parser for vector commutative diagrams -> DiagramGraph -> editable tikz-cd."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from pdf2latex.fonts import MappedKind, map_glyph
from pdf2latex.model import BBox, Disposition, Glyph, PageIR, VectorPath


@dataclass
class _Arrow:
    shaft: VectorPath
    tail: tuple[float, float]
    head: tuple[float, float]
    kind: str  # "horizontal", "vertical", "diagonal"

    @property
    def midpoint(self) -> tuple[float, float]:
        return ((self.tail[0] + self.head[0]) * 0.5, (self.tail[1] + self.head[1]) * 0.5)

    @property
    def bbox(self) -> BBox:
        return BBox(
            min(self.tail[0], self.head[0]),
            min(self.tail[1], self.head[1]),
            max(self.tail[0], self.head[0]),
            max(self.tail[1], self.head[1]),
        )


@dataclass
class DiagramNode:
    node_id: str
    row: int
    col: int
    bbox: BBox
    latex: str
    glyphs: list[Glyph] = field(default_factory=list)


@dataclass
class DiagramEdge:
    src_id: str
    dst_id: str
    label_latex: str = ""
    swap_label: bool = False
    tail: tuple[float, float] = (0.0, 0.0)
    head: tuple[float, float] = (0.0, 0.0)
    label_glyphs: list[Glyph] = field(default_factory=list)


@dataclass
class DiagramGraph:
    diagram_id: str
    page: int
    bbox: BBox
    nodes: list[DiagramNode]
    edges: list[DiagramEdge]
    tikzcd_code: str
    consumed_glyph_ids: set[str] = field(default_factory=set)


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _shaft_endpoints(vp: VectorPath) -> tuple[tuple[float, float], tuple[float, float], str]:
    bb = vp.bbox
    if vp.ops == ["re"]:
        if bb.width >= bb.height:
            return ((bb.x0, bb.cy), (bb.x1, bb.cy), "horizontal")
        return ((bb.cx, bb.y0), (bb.cx, bb.y1), "vertical")

    pts = vp.points
    if len(pts) >= 2:
        best_pair = (pts[0], pts[1])
        best_d = -1.0
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                d = _dist(pts[i], pts[j])
                if d > best_d:
                    best_d = d
                    best_pair = (pts[i], pts[j])
        return (best_pair[0], best_pair[1], "diagonal")
    return ((bb.x0, bb.y0), (bb.x1, bb.y1), "diagonal")


def _build_arrows(paths: list[VectorPath]) -> list[_Arrow]:
    shafts = [p for p in paths if p.role == "diagram_shaft"]
    heads = [p for p in paths if p.role == "diagram_head"]
    arrows: list[_Arrow] = []
    for sh in shafts:
        p1, p2, kind = _shaft_endpoints(sh)
        near1 = sum(1 for h in heads if _dist((h.bbox.cx, h.bbox.cy), p1) <= 10.5)
        near2 = sum(1 for h in heads if _dist((h.bbox.cx, h.bbox.cy), p2) <= 10.5)
        if near1 > near2:
            tail, head = p2, p1
        else:
            tail, head = p1, p2
        arrows.append(_Arrow(shaft=sh, tail=tail, head=head, kind=kind))
    return arrows


def _point_to_box_dist(pt: tuple[float, float], bb: BBox) -> float:
    dx = max(bb.x0 - pt[0], 0.0, pt[0] - bb.x1)
    dy = max(bb.y0 - pt[1], 0.0, pt[1] - bb.y1)
    return math.hypot(dx, dy)


def _point_to_segment_dist(
    pt: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
) -> float:
    vx, vy = b[0] - a[0], b[1] - a[1]
    wx, wy = pt[0] - a[0], pt[1] - a[1]
    c1 = vx * wx + vy * wy
    if c1 <= 0:
        return math.hypot(pt[0] - a[0], pt[1] - a[1])
    c2 = vx * vx + vy * vy
    if c2 <= c1:
        return math.hypot(pt[0] - b[0], pt[1] - b[1])
    t = c1 / c2
    px, py = a[0] + t * vx, a[1] + t * vy
    return math.hypot(pt[0] - px, pt[1] - py)


def _group_bbox(grp: list[Glyph]) -> BBox:
    return BBox(
        min(g.bbox.x0 for g in grp),
        min(g.bbox.y0 for g in grp),
        max(g.bbox.x1 for g in grp),
        max(g.bbox.y1 for g in grp),
    )


def _segment_intersects_gap(a: _Arrow, b1: BBox, b2: BBox) -> bool:
    """Return True if an arrow's shaft crosses horizontally/vertically between two glyph bboxes."""
    gap_x0 = min(b1.x1, b2.x1)
    gap_x1 = max(b1.x0, b2.x0)
    mid_y = (b1.cy + b2.cy) * 0.5
    if gap_x1 > gap_x0 and a.kind == "vertical":
        if gap_x0 - 1.0 <= a.bbox.cx <= gap_x1 + 1.0 and a.bbox.y0 <= mid_y <= a.bbox.y1:
            return True
    return False


def _group_diagram_tokens(glyphs: list[Glyph], arrows: list[_Arrow]) -> list[list[Glyph]]:
    """Cluster nearby glyphs inside diagram regions into object/label token groups."""
    non_space = [g for g in glyphs if g.char.strip()]
    if not non_space:
        return []
    n = len(non_space)
    visited = [False] * n
    groups: list[list[Glyph]] = []
    for i in range(n):
        if visited[i]:
            continue
        comp: list[Glyph] = []
        stack = [i]
        visited[i] = True
        while stack:
            cur = stack.pop()
            comp.append(non_space[cur])
            b_cur = non_space[cur].bbox
            for j in range(n):
                if visited[j]:
                    continue
                b_j = non_space[j].bbox
                same_band = abs(non_space[cur].baseline_y - non_space[j].baseline_y) <= 6.5
                h_gap = max(0.0, max(b_cur.x0 - b_j.x1, b_j.x0 - b_cur.x1))
                v_gap = max(0.0, max(b_cur.y0 - b_j.y1, b_j.y0 - b_cur.y1))
                x_overlap = min(b_cur.x1, b_j.x1) - max(b_cur.x0, b_j.x0) > -2.5
                if same_band and h_gap <= 11.5:
                    # Do not merge across a vertical arrow shaft separating two labels/nodes
                    if any(_segment_intersects_gap(a, b_cur, b_j) for a in arrows):
                        continue
                    visited[j] = True
                    stack.append(j)
                elif x_overlap and v_gap <= 7.5 and max(b_cur.width, b_j.width) <= 18.0:
                    # Vertical product stack (e.g. A_1 / x / : / x / A_n on p.237)
                    # Do not merge across a horizontal arrow shaft
                    mid_x = (b_cur.cx + b_j.cx) * 0.5
                    gap_y0, gap_y1 = min(b_cur.y1, b_j.y1), max(b_cur.y0, b_j.y0)
                    blocked = any(
                        a.kind == "horizontal"
                        and gap_y0 - 2.0 <= a.bbox.cy <= gap_y1 + 2.0
                        and a.bbox.x0 <= mid_x <= a.bbox.x1
                        for a in arrows
                    )
                    if not blocked:
                        visited[j] = True
                        stack.append(j)
        groups.append(comp)
    groups.sort(key=lambda grp: (min(g.bbox.y0 for g in grp), min(g.bbox.x0 for g in grp)))
    return groups


def _single_line_diagram_latex(glyphs: list[Glyph]) -> str:
    """Serialize a single-line diagram label/node with accurate sub/superscript anchors."""
    gs = sorted(glyphs, key=lambda g: (round(g.origin_x, 1), g.render_order))
    if not gs:
        return ""

    # Compute main baseline anchor:
    # Exclude U+02DA (shifted ring) and oversized 14pt parens from biasing baseline.
    # For equal-weight bins (e.g. 2-char `μ_T` or `T^3`), prefer the LEFTMOST glyph's baseline!
    bins: dict[float, list[Glyph]] = {}
    for g in gs:
        if g.codepoint == 0x02DA or (g.char in "()[]" and g.size > 12.5):
            continue
        b = round(g.baseline_y * 2.0) / 2.0
        bins.setdefault(b, []).append(g)

    if bins:
        leftmost_x = min(g.origin_x for g in gs)
        def bin_key(kv: tuple[float, list[Glyph]]) -> tuple[float, int, float]:
            _y, members = kv
            # Weight 12pt glyphs higher than 10pt/9pt glyphs
            w = sum(2.0 if m.size >= 11.5 else 1.0 for m in members)
            has_leftmost = 1 if any(abs(m.origin_x - leftmost_x) <= 2.0 for m in members) else 0
            # Tie-break: higher weight, then contains leftmost glyph, then higher on page (smaller y)
            return (w, has_leftmost, -_y)
        anchor_y = max(bins.items(), key=bin_key)[0]
    else:
        anchor_y = gs[0].baseline_y

    def glyph_tok(g: Glyph) -> str:
        m = map_glyph(g)
        if m.kind in (MappedKind.EXCLUDED_CONTROL, MappedKind.WHITESPACE):
            return ""
        tok = m.latex
        if not g.is_symbol and tok == "_":
            tok = r"\_"
        if g.is_bold and tok.isalnum():
            return f"\\mathbf{{{tok}}}"
        return tok

    out: list[str] = []
    i = 0
    while i < len(gs):
        g = gs[i]
        dy = g.baseline_y - anchor_y
        role = "main"
        # Delimiters, binary operators (\otimes, \times), underscores, and U+02DA ring are never scripts;
        # also never mark the very first glyph of a diagram label as a leading superscript!
        if g.codepoint not in (0x02DA, 0x2297, 0x00D7) and g.char not in "()[]{}|_":
            if dy > 1.4 and i > 0:
                role = "sub"
            elif dy < -1.4 and i > 0:
                role = "sup"
        if role == "main":
            tok = glyph_tok(g)
            if out and out[-1].startswith("\\") and tok and tok[0].isalpha():
                out.append(" ")
            out.append(tok)
            i += 1
        else:
            script_toks: list[str] = []
            while i < len(gs):
                gi = gs[i]
                dyi = gi.baseline_y - anchor_y
                ri = "main"
                if gi.codepoint != 0x02DA and gi.char not in "()[]{}|_":
                    if dyi > 1.4:
                        ri = "sub"
                    elif dyi < -1.4:
                        ri = "sup"
                if ri != role:
                    break
                t = glyph_tok(gi)
                if script_toks and script_toks[-1].startswith("\\") and t and t[0].isalpha():
                    script_toks.append(" ")
                script_toks.append(t)
                i += 1
            body = "".join(script_toks).strip()
            if body:
                op = "_" if role == "sub" else "^"
                if not out:
                    out.append("{}")
                out.append(f"{op}{{{body}}}")

    res = "".join(out).strip()
    # Normalize standard multi-letter diagram identifiers and `x` used as `\times` in monoid labels
    for ident in ("iso", "id"):
        res = res.replace(f"{ident}x", f"\\mathrm{{{ident}}}\\times ")
        res = res.replace(f"x{ident}", f"\\times\\mathrm{{{ident}}}")
        if res == ident:
            res = f"\\mathrm{{{ident}}}"
        else:
            res = res.replace(f"{ident}_", f"\\mathrm{{{ident}}}_")
            res = res.replace(f"{ident}\\otimes", f"\\mathrm{{{ident}}}\\otimes")
            res = res.replace(f"\\otimes{ident}", f"\\otimes\\mathrm{{{ident}}}")
    res = res.replace("1xA", r"1\times A").replace("Ax1", r"A\times 1")
    res = res.replace("**", "^{**}")
    return res


def _glyphs_to_math_latex(glyphs: list[Glyph]) -> str:
    non_space = [g for g in glyphs if g.char.strip()]
    if not non_space:
        return ""
    ys = sorted(g.baseline_y for g in non_space)
    if ys[-1] - ys[0] > 16.0:
        rows: list[list[Glyph]] = []
        for g in sorted(non_space, key=lambda x: (x.baseline_y, x.origin_x)):
            if not rows or abs(g.baseline_y - rows[-1][0].baseline_y) > 7.5:
                rows.append([g])
            else:
                rows[-1].append(g)
        parts = [_single_line_diagram_latex(r) for r in rows]
        cleaned: list[str] = []
        for p in parts:
            if p.strip() in (":", "."):
                cleaned.append(r"\vdots")
            else:
                cleaned.append(p)
        return r"\begin{array}{c}" + r" \\ ".join(cleaned) + r"\end{array}"
    return _single_line_diagram_latex(non_space)


def _cluster_1d(values: list[float], tol: float = 24.0) -> list[float]:
    if not values:
        return []
    sv = sorted(values)
    groups: list[list[float]] = [[sv[0]]]
    for v in sv[1:]:
        if v - groups[-1][-1] <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [round(sum(g) / len(g), 2) for g in groups]


def _nearest_idx(val: float, centers: list[float]) -> int:
    return min(range(len(centers)), key=lambda i: abs(centers[i] - val))


def _serialize_tikzcd(nodes: list[DiagramNode], edges: list[DiagramEdge]) -> str:
    if not nodes:
        return ""
    max_r = max(n.row for n in nodes)
    max_c = max(n.col for n in nodes)
    by_id = {n.node_id: n for n in nodes}
    grid: dict[tuple[int, int], DiagramNode] = {(n.row, n.col): n for n in nodes}
    outgoing: dict[str, list[DiagramEdge]] = {}
    for e in edges:
        outgoing.setdefault(e.src_id, []).append(e)

    row_lines: list[str] = []
    for r in range(max_r + 1):
        cells: list[str] = []
        for c in range(max_c + 1):
            node = grid.get((r, c))
            if node is None:
                cells.append("")
                continue
            node_tex = node.latex
            if node_tex.startswith("["):
                node_tex = "{" + node_tex + "}"
            cell_parts = [node_tex]
            for e in outgoing.get(node.node_id, []):
                dst = by_id.get(e.dst_id)
                if dst is None:
                    continue
                dr = dst.row - node.row
                dc = dst.col - node.col
                dir_str = ("d" * dr if dr > 0 else "u" * (-dr)) + (
                    "r" * dc if dc > 0 else "l" * (-dc)
                )
                if not dir_str:
                    continue
                if e.label_latex:
                    swap = "'" if e.swap_label else ""
                    cell_parts.append(f'\\arrow[{dir_str}, "{{{e.label_latex}}}"{swap}]')
                else:
                    cell_parts.append(f"\\arrow[{dir_str}]")
            cells.append(" ".join(cell_parts))
        row_lines.append("  " + " & ".join(cells))

    body = " \\\\\n".join(row_lines)
    return "\\[\n\\begin{tikzcd}\n" + body + "\n\\end{tikzcd}\n\\]"


def parse_vector_diagrams(page_ir: PageIR) -> list[DiagramGraph]:
    """Reconstruct all vector commutative diagrams on page_ir into DiagramGraph + tikz-cd."""
    arrows = _build_arrows(page_ir.paths)
    if not arrows:
        return []

    # Step 1: Identify prose lines on the page so prose never bleeds into diagram tokens.
    # Group ALL glyphs (including spaces) by baseline band; a line with >= 3 English words (len >= 3)
    # and x-span > 110pt is prose, never a diagram label.
    prose_y_bands: list[tuple[float, float]] = []
    by_y: dict[int, list[Glyph]] = {}
    for g in page_ir.glyphs:
        by_y.setdefault(int(round(g.baseline_y / 4.0)), []).append(g)
    for gs in by_y.values():
        non_sp = [g for g in gs if g.char.strip()]
        if len(non_sp) < 12:
            continue
        ordered = sorted(gs, key=lambda x: x.origin_x)
        txt = "".join(g.char for g in ordered)
        words = [w for w in "".join(c if c.isalpha() else " " for c in txt).split() if len(w) >= 3]
        x_span = max(g.bbox.x1 for g in non_sp) - min(g.bbox.x0 for g in non_sp)
        if len(words) >= 3 and x_span > 110.0:
            prose_y_bands.append((min(g.bbox.y0 for g in non_sp) - 1.5, max(g.bbox.y1 for g in non_sp) + 1.5))

    def is_prose_glyph(g: Glyph) -> bool:
        return any(y0 <= g.bbox.cy <= y1 for y0, y1 in prose_y_bands)

    # Step 2: Collect all candidate diagram glyphs within broad reach of any arrow
    cand_glyphs = [
        g
        for g in page_ir.glyphs
        if g.disposition == Disposition.PENDING
        and not is_prose_glyph(g)
        and any(a.bbox.expanded(95.0, 32.0).contains_point(g.bbox.cx, g.bbox.cy) for a in arrows)
    ]

    # Step 3: Build token groups globally across diagram regions
    all_groups = _group_diagram_tokens(cand_glyphs, arrows)
    group_boxes = [_group_bbox(grp) for grp in all_groups]

    # Step 4: Cluster arrows into diagrams via BOTH spatial proximity AND shared node token groups!
    n_arr = len(arrows)
    adj: list[set[int]] = [set() for _ in range(n_arr)]
    for i in range(n_arr):
        bi = arrows[i].bbox.expanded(26.0, 26.0)
        for j in range(i + 1, n_arr):
            if bi.intersects(arrows[j].bbox):
                adj[i].add(j)
                adj[j].add(i)

    # Bridge arrows that share an endpoint token group (fixes wide nodes like page 79 & vertical stacks like page 237!)
    group_to_arrows: dict[int, list[int]] = {}
    for ai, arr in enumerate(arrows):
        for ep in (arr.tail, arr.head):
            best_gi = -1
            best_d = 999.0
            for gi, gbb in enumerate(group_boxes):
                d = _point_to_box_dist(ep, gbb)
                if d < best_d:
                    best_d = d
                    best_gi = gi
            if best_gi >= 0 and best_d <= 22.0:
                group_to_arrows.setdefault(best_gi, []).append(ai)
    for arr_list in group_to_arrows.values():
        for i in range(len(arr_list)):
            for j in range(i + 1, len(arr_list)):
                a1, a2 = arr_list[i], arr_list[j]
                adj[a1].add(a2)
                adj[a2].add(a1)

    visited = [False] * n_arr
    arrow_clusters: list[list[_Arrow]] = []
    for i in range(n_arr):
        if visited[i]:
            continue
        comp: list[_Arrow] = []
        stack = [i]
        visited[i] = True
        while stack:
            cur = stack.pop()
            comp.append(arrows[cur])
            for nxt in adj[cur]:
                if not visited[nxt]:
                    visited[nxt] = True
                    stack.append(nxt)
        arrow_clusters.append(comp)
    arrow_clusters.sort(key=lambda c: (min(a.bbox.y0 for a in c), min(a.bbox.x0 for a in c)))

    # Step 5: Assign each token group to its closest arrow cluster
    cluster_boxes = []
    for cl in arrow_clusters:
        bb = cl[0].bbox
        for a in cl[1:]:
            bb = bb.union(a.bbox)
        cluster_boxes.append(bb)

    cluster_token_indices: list[list[int]] = [[] for _ in arrow_clusters]
    for gi, gbb in enumerate(group_boxes):
        best_ci = -1
        best_d = 999.0
        for ci, cl in enumerate(arrow_clusters):
            d_seg = min(_point_to_segment_dist((gbb.cx, gbb.cy), a.tail, a.head) for a in cl)
            d_end = min(
                min(_point_to_box_dist(a.tail, gbb), _point_to_box_dist(a.head, gbb))
                for a in cl
            )
            d = min(d_seg, d_end)
            if d < best_d:
                best_d = d
                best_ci = ci
        if best_ci >= 0 and best_d <= 36.0:
            cluster_token_indices[best_ci].append(gi)

    diagrams: list[DiagramGraph] = []
    for c_idx, (cl, tok_idxs) in enumerate(zip(arrow_clusters, cluster_token_indices), start=1):
        if not tok_idxs:
            continue

        # Identify endpoint owner token groups -> NODES; remaining -> EDGE LABELS
        endpoint_owners: set[int] = set()
        for a in cl:
            for ep in (a.tail, a.head):
                best_gi = -1
                best_d = 999.0
                for gi in tok_idxs:
                    d = _point_to_box_dist(ep, group_boxes[gi])
                    if d < best_d:
                        best_d = d
                        best_gi = gi
                if best_gi >= 0 and best_d <= 22.0:
                    endpoint_owners.add(best_gi)

        node_idxs = [gi for gi in tok_idxs if gi in endpoint_owners]
        label_idxs = [gi for gi in tok_idxs if gi not in endpoint_owners]
        if len(node_idxs) < 2:
            continue

        row_centers = _cluster_1d([group_boxes[gi].cy for gi in node_idxs], tol=24.0)
        col_centers = _cluster_1d([group_boxes[gi].cx for gi in node_idxs], tol=32.0)

        nodes: list[DiagramNode] = []
        used_cells: dict[tuple[int, int], DiagramNode] = {}
        for ni, gi in enumerate(node_idxs, start=1):
            gbb = group_boxes[gi]
            r = _nearest_idx(gbb.cy, row_centers)
            c = _nearest_idx(gbb.cx, col_centers)
            while (r, c) in used_cells:
                c += 1
            nd = DiagramNode(
                node_id=f"n{ni}",
                row=r,
                col=c,
                bbox=gbb,
                latex=_glyphs_to_math_latex(all_groups[gi]),
                glyphs=all_groups[gi],
            )
            nodes.append(nd)
            used_cells[(r, c)] = nd

        edges: list[DiagramEdge] = []
        for a in cl:
            src = min(nodes, key=lambda nd: _point_to_box_dist(a.tail, nd.bbox))
            dst = min(nodes, key=lambda nd: _point_to_box_dist(a.head, nd.bbox))
            if src.node_id == dst.node_id:
                continue
            edges.append(DiagramEdge(src_id=src.node_id, dst_id=dst.node_id, tail=a.tail, head=a.head))

        for gi in label_idxs:
            if not edges:
                break
            gbb = group_boxes[gi]
            best_e = min(edges, key=lambda e: _point_to_segment_dist((gbb.cx, gbb.cy), e.tail, e.head))
            lbl = _glyphs_to_math_latex(all_groups[gi])
            best_e.label_latex = (best_e.label_latex + " " + lbl).strip() if best_e.label_latex else lbl
            best_e.label_glyphs.extend(all_groups[gi])
            vx, vy = best_e.head[0] - best_e.tail[0], best_e.head[1] - best_e.tail[1]
            wx, wy = gbb.cx - best_e.tail[0], gbb.cy - best_e.tail[1]
            best_e.swap_label = (vx * wy - vy * wx) > 0

        full_bb = cluster_boxes[c_idx - 1]
        consumed: set[str] = set()
        for nd in nodes:
            full_bb = full_bb.union(nd.bbox)
            for g in nd.glyphs:
                g.mark(Disposition.COMBINED, "vector_diagram_node")
                consumed.add(g.glyph_id)
        for e in edges:
            for g in e.label_glyphs:
                full_bb = full_bb.union(g.bbox)
                g.mark(Disposition.COMBINED, "vector_diagram_edge_label")
                consumed.add(g.glyph_id)
        for g in page_ir.glyphs:
            if (
                g.disposition == Disposition.PENDING
                and not g.char.strip()
                and full_bb.expanded(4.0, 4.0).contains_point(g.bbox.cx, g.bbox.cy)
            ):
                g.mark(Disposition.EXCLUDED, "vector_diagram_whitespace")
                consumed.add(g.glyph_id)

        diagrams.append(
            DiagramGraph(
                diagram_id=f"p{page_ir.page:03d}_d{c_idx:02d}",
                page=page_ir.page,
                bbox=full_bb,
                nodes=nodes,
                edges=edges,
                tikzcd_code=_serialize_tikzcd(nodes, edges),
                consumed_glyph_ids=consumed,
            )
        )

    diagrams.sort(key=lambda d: (d.bbox.y0, d.bbox.x0))
    return diagrams
