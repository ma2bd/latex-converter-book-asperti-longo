"""Deterministic geometric parser for 1-bit Classic Mac QuickDraw raster diagrams -> editable tikz-cd.

Extracts connected components directly from the source PDF's embedded 1-bit monochrome
images at build time:
  1. Recognizes text glyphs via exact Classic Mac QuickDraw 72-dpi bitmap font hashing.
  2. Extracts solid straight/curved arrows (via pixel-skeleton geodesic diameter & tip density)
     and dashed/dotted straight/curved arrows (via collinear dash/dot + arrowhead clustering).
  3. Splits side-by-side diagrams inside a single bitmap image, maps nodes onto a 2D grid,
     associates edge labels with left/right swap side, handles parallel arrows (`shift left/right`)
     and curved arrows (`bend left/right`), and serializes clean editable `tikz-cd`.
"""

from __future__ import annotations

import collections
import io
import math
from dataclasses import dataclass, field

import numpy as np
import pymupdf
from PIL import Image

from pdf2latex.diagrams.mac_bitmap_font import MAC_BITMAP_FONT, BitmapGlyphSpec, hash_bitmap
from pdf2latex.model import BBox, RasterImage


@dataclass
class _Comp:
    x0: int
    y0: int
    x1: int
    y1: int
    pts: list[tuple[int, int]]  # (y, x)
    spec: BitmapGlyphSpec | None = None

    @property
    def w(self) -> int:
        return self.x1 - self.x0

    @property
    def h(self) -> int:
        return self.y1 - self.y0

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) * 0.5

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) * 0.5

    @property
    def bbox(self) -> BBox:
        return BBox(float(self.x0), float(self.y0), float(self.x1), float(self.y1))


@dataclass
class _RArrow:
    tail: tuple[float, float]
    head: tuple[float, float]
    dashed: bool = False
    bend: str = ""  # "", "bend left", "bend right"
    is_equals: bool = False
    is_single_shaft: bool = False
    has_true_head: bool = False
    pts_bbox: BBox = field(default_factory=lambda: BBox(0, 0, 0, 0))
    path_pts: list[tuple[float, float]] = field(default_factory=list)

    @property
    def bbox(self) -> BBox:
        if self.path_pts:
            xs = [p[0] for p in self.path_pts]
            ys = [p[1] for p in self.path_pts]
            return BBox(min(xs), min(ys), max(xs), max(ys))
        return BBox(
            min(self.tail[0], self.head[0]),
            min(self.tail[1], self.head[1]),
            max(self.tail[0], self.head[0]),
            max(self.tail[1], self.head[1]),
        )


def _point_to_arrow_dist(pt: tuple[float, float], arrow: _RArrow) -> float:
    """Minimum Euclidean distance from `pt` to the actual pixel polyline of `arrow` (prevents curved
    arrows whose chord crosses straight arrows from stealing straight arrows' labels)."""
    pts = arrow.path_pts
    if len(pts) >= 2:
        return min(_point_to_segment_dist(pt, a, b) for a, b in zip(pts, pts[1:]))
    return _point_to_segment_dist(pt, arrow.tail, arrow.head)


@dataclass
class _RGlyph:
    x0: float
    y0: float
    x1: float
    y1: float
    latex: str
    kind: str = "glyph"  # glyph or comma_or_prime

    @property
    def bbox(self) -> BBox:
        return BBox(self.x0, self.y0, self.x1, self.y1)


@dataclass
class RasterDiagramResult:
    """Result of deterministic raster-to-tikzcd reconstruction for a single embedded bitmap."""

    image_id: str
    page: int
    success: bool
    tikzcd_blocks: list[str] = field(default_factory=list)
    diagram_count: int = 0
    node_count: int = 0
    edge_count: int = 0
    unrecognized_components: int = 0
    reason: str = ""


def _extract_ccs(ink: np.ndarray) -> list[_Comp]:
    h, w = ink.shape
    vis = np.zeros((h, w), dtype=bool)
    comps: list[_Comp] = []
    for y in range(h):
        for x in range(w):
            if ink[y, x] and not vis[y, x]:
                st = [(y, x)]
                vis[y, x] = True
                pts: list[tuple[int, int]] = []
                y0 = y1 = y
                x0 = x1 = x
                while st:
                    cy, cx = st.pop()
                    pts.append((cy, cx))
                    if cy < y0:
                        y0 = cy
                    if cy > y1:
                        y1 = cy
                    if cx < x0:
                        x0 = cx
                    if cx > x1:
                        x1 = cx
                    for dy in (-1, 0, 1):
                        ny = cy + dy
                        if 0 <= ny < h:
                            for dx in (-1, 0, 1):
                                nx = cx + dx
                                if 0 <= nx < w and ink[ny, nx] and not vis[ny, nx]:
                                    vis[ny, nx] = True
                                    st.append((ny, nx))
                comps.append(_Comp(x0=x0, y0=y0, x1=x1 + 1, y1=y1 + 1, pts=pts))
    return comps


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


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
    return math.hypot(pt[0] - (a[0] + t * vx), pt[1] - (a[1] + t * vy))


def _geodesic_endpoints(pts: list[tuple[int, int]]) -> tuple[tuple[int, int], tuple[int, int], list[tuple[int, int]]]:
    """2-pass BFS on 8-connected pixel graph to find geodesic diameter endpoints and path."""
    pt_set = set(pts)

    def bfs(start: tuple[int, int]) -> tuple[tuple[int, int], dict[tuple[int, int], tuple[int, int] | None]]:
        q = collections.deque([start])
        parent: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
        farthest = start
        while q:
            cur = q.popleft()
            farthest = cur
            cy, cx = cur
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dy == 0 and dx == 0:
                        continue
                    nb = (cy + dy, cx + dx)
                    if nb in pt_set and nb not in parent:
                        parent[nb] = cur
                        q.append(nb)
        return farthest, parent

    u, _ = bfs(pts[0])
    v, parent = bfs(u)
    path: list[tuple[int, int]] = []
    cur: tuple[int, int] | None = v
    while cur is not None:
        path.append(cur)
        cur = parent[cur]
    path.reverse()
    return u, v, path


def _max_perp_dev(path: list[tuple[int, int]]) -> tuple[float, int, float]:
    """Return (max_abs_dev, argmax_idx, signed_dev) of pixel path from its chord."""
    if len(path) < 3:
        return 0.0, 0, 0.0
    y0, x0 = float(path[0][0]), float(path[0][1])
    y1, x1 = float(path[-1][0]), float(path[-1][1])
    vx, vy = x1 - x0, y1 - y0
    chord = math.hypot(vx, vy)
    if chord < 1e-6:
        return 0.0, 0, 0.0
    max_d = 0.0
    best_k = 0
    signed_best = 0.0
    for k in range(1, len(path) - 1):
        py, px = float(path[k][0]), float(path[k][1])
        sp = (vx * (py - y0) - vy * (px - x0)) / chord
        if abs(sp) > max_d:
            max_d = abs(sp)
            best_k = k
            signed_best = sp
    return max_d, best_k, signed_best


def _make_arrow_from_path(
    path: list[tuple[int, int]],
    pt_set: set[tuple[int, int]],
    *,
    force_head_at_end: bool | None = None,
) -> _RArrow | None:
    if len(path) < 8:
        return None
    p1 = (float(path[0][1]), float(path[0][0]))
    p2 = (float(path[-1][1]), float(path[-1][0]))
    chord = _dist(p1, p2)
    if chord < 12.0:
        return None

    def local_mass(pt: tuple[float, float], r: int = 5) -> int:
        px, py = int(pt[0]), int(pt[1])
        return sum(
            1
            for dy in range(-r, r + 1)
            for dx in range(-r, r + 1)
            if (py + dy, px + dx) in pt_set
        )

    m1 = local_mass(p1, 5)
    m2 = local_mass(p2, 5)
    if m1 == m2:
        m1 = local_mass(p1, 7)
        m2 = local_mass(p2, 7)

    xs = [p[1] for p in path]
    ys = [p[0] for p in path]
    bb = BBox(float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys)))

    if force_head_at_end is True:
        tail, head = p1, p2
        path_dir = path
        is_equals = False
    elif force_head_at_end is False:
        tail, head = p2, p1
        path_dir = list(reversed(path))
        is_equals = False
    else:
        is_equals = max(m1, m2) <= 10 and (bb.height <= 2.5 or bb.width <= 2.5)
        if m1 > m2:
            tail, head = p2, p1
            path_dir = list(reversed(path))
        else:
            tail, head = p1, p2
            path_dir = path

    bend = ""
    max_d, _k, signed_d = _max_perp_dev(path_dir)
    if chord > 20.0 and max_d / chord >= 0.11 and max_d >= 5.0:
        bend = "bend left" if signed_d < 0 else "bend right"

    step = max(1, len(path_dir) // 20)
    sampled = [(float(p[1]), float(p[0])) for p in path_dir[::step]]
    end_pt = (float(path_dir[-1][1]), float(path_dir[-1][0]))
    if not sampled or sampled[-1] != end_pt:
        sampled.append(end_pt)

    has_true_head = (not is_equals) and (force_head_at_end is not None or abs(m1 - m2) >= 4)

    return _RArrow(
        tail=tail,
        head=head,
        dashed=False,
        bend=bend,
        is_equals=is_equals,
        is_single_shaft=is_equals,
        has_true_head=has_true_head,
        pts_bbox=bb,
        path_pts=sampled,
    )


def _decompose_crossing_arrows(comp: _Comp, ink: np.ndarray) -> list[_RArrow] | None:
    """Decompose a connected component containing crossing/branching solid arrows into individual
    `_RArrow` edges via (1) ray-marching from 1px `deg1` tails through crossings, (2) cone-tip
    straight-line matching for thicker (2px) shafts, and (3) curved-arc peeling on leftovers."""
    h, w = ink.shape
    pt_set = set(comp.pts)
    _u, _v, path = _geodesic_endpoints(comp.pts)
    pmask = np.zeros((h, w), dtype=bool)
    for py, px in path:
        pmask[max(0, py - 4) : min(h, py + 5), max(0, px - 4) : min(w, px + 5)] = True
    far = [p for p in comp.pts if not pmask[p[0], p[1]]]
    if len(far) < 12:
        return None  # simple single arrow or V-corner

    def _nbs(py: int, px: int) -> list[tuple[int, int]]:
        return [
            (py + dy, px + dx)
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
            if (dy or dx) and (py + dy, px + dx) in pt_set
        ]

    def _make_straight_arrow(
        t_pt: tuple[float, float], h_pt: tuple[float, float], *, known_tail: bool
    ) -> _RArrow | None:
        chord = _dist(t_pt, h_pt)
        if chord < 14.0:
            return None
        steps = max(2, int(chord))
        dx, dy = (h_pt[0] - t_pt[0]) / chord, (h_pt[1] - t_pt[1]) / chord
        raw_path = [(int(round(t_pt[1] + dy * s)), int(round(t_pt[0] + dx * s))) for s in range(steps + 1)]
        return _make_arrow_from_path(
            raw_path,
            pt_set,
            force_head_at_end=True if known_tail else None,
        )

    # Phase 1: Ray-march from every degree-1 tail (handles 1px crossings, antiparallel double diagonals,
    # and converging arrowheads cleanly without ever getting confused at junctions).
    deg1 = [p for p in comp.pts if len(_nbs(*p)) == 1]
    raw_rays: list[tuple[tuple[float, float], tuple[float, float], int]] = []
    for tail in deg1:
        cur = tail
        prev: tuple[int, int] | None = None
        walk = [cur]
        for _ in range(25):
            ns = [p for p in _nbs(*cur) if p != prev]
            if len(ns) != 1:
                break
            prev, cur = cur, ns[0]
            walk.append(cur)
        if len(walk) < 5:
            continue
        ty, tx = float(tail[0]), float(tail[1])
        ey, ex = float(walk[-1][0]), float(walk[-1][1])
        l0 = math.hypot(ex - tx, ey - ty)
        if l0 < 4.0:
            continue
        base_ang = math.atan2(ey - ty, ex - tx)
        best_run = (0, tx, ty)
        for da_deg in (-4.0, -3.0, -2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0):
            ang = base_ang + math.radians(da_deg)
            cdx, cdy = math.cos(ang), math.sin(ang)
            miss = 0
            last_hit_t = 0
            for t in range(1, max(h, w) * 2):
                sx = int(round(tx + cdx * t))
                sy = int(round(ty + cdy * t))
                if not (0 <= sy < h and 0 <= sx < w):
                    break
                if (sy, sx) in pt_set or any(
                    (sy + oy, sx + ox) in pt_set for oy, ox in ((-1, 0), (1, 0), (0, -1), (0, 1))
                ):
                    miss = 0
                    last_hit_t = t
                else:
                    miss += 1
                    if miss >= 4:
                        break
            if last_hit_t > best_run[0]:
                best_run = (last_hit_t, tx + cdx * last_hit_t, ty + cdy * last_hit_t)
        if best_run[0] >= 16:
            raw_rays.append(((tx, ty), (best_run[1], best_run[2]), best_run[0]))

    # Deduplicate identical rays (only when endpoints coincide within 2.2px, so antiparallel
    # double arrows 3.5–4.5px apart like `g_i^+` / `g_i^-` in p252_i01 both stay intact!)
    dedup_rays: list[tuple[tuple[float, float], tuple[float, float], int]] = []
    for t_pt, h_pt, rlen in sorted(raw_rays, key=lambda x: -x[2]):
        if any(
            (_dist(t_pt, dt) <= 2.2 and _dist(h_pt, dh) <= 2.2)
            or (_dist(t_pt, dh) <= 2.2 and _dist(h_pt, dt) <= 2.2)
            for dt, dh, _ in dedup_rays
        ):
            continue
        dedup_rays.append((t_pt, h_pt, rlen))

    found: list[_RArrow] = []
    covered = np.zeros((h, w), dtype=bool)
    for t_pt, h_pt, _rlen in dedup_rays:
        arr = _make_straight_arrow(t_pt, h_pt, known_tail=True)
        if arr is not None:
            found.append(arr)
            L = max(1.0, _dist(t_pt, h_pt))
            dx, dy = (h_pt[0] - t_pt[0]) / L, (h_pt[1] - t_pt[1]) / L
            for s in range(int(L) + 1):
                sx = int(round(t_pt[0] + dx * s))
                sy = int(round(t_pt[1] + dy * s))
                covered[max(0, sy - 3) : min(h, sy + 4), max(0, sx - 3) : min(w, sx + 4)] = True

    # Phase 2: Cone-tip straight-line matching on uncovered pixels (handles 2px-wide vertical arrows like p141_i01)
    rem_pts = [p for p in comp.pts if not covered[p[0], p[1]]]
    if len(rem_pts) >= 20:
        tip_cands: list[tuple[int, int, float]] = []
        for py, px in comp.pts:
            if covered[py, px]:
                continue
            angs = []
            for dy in range(-7, 8):
                for dx in range(-7, 8):
                    r2 = dy * dy + dx * dx
                    if 16 <= r2 <= 49 and (py + dy, px + dx) in pt_set:
                        angs.append(math.atan2(dy, dx))
            if not angs:
                continue
            angs.sort()
            gaps = [angs[i + 1] - angs[i] for i in range(len(angs) - 1)] + [2 * math.pi - angs[-1] + angs[0]]
            if (2 * math.pi - max(gaps)) <= math.radians(115):
                mx = sum(math.cos(a) for a in angs) / len(angs)
                my = sum(math.sin(a) for a in angs) / len(angs)
                tip_cands.append((py, px, math.atan2(my, mx)))

        t_used = [False] * len(tip_cands)
        tips: list[tuple[int, int, float, float]] = []
        for i in range(len(tip_cands)):
            if t_used[i]:
                continue
            cl = [tip_cands[i]]
            t_used[i] = True
            st = [i]
            while st:
                ci = st.pop()
                cy, cx = tip_cands[ci][0], tip_cands[ci][1]
                for j in range(len(tip_cands)):
                    if not t_used[j] and math.hypot(tip_cands[j][0] - cy, tip_cands[j][1] - cx) <= 7.0:
                        t_used[j] = True
                        cl.append(tip_cands[j])
                        st.append(j)
            ux = sum(math.cos(t[2]) for t in cl)
            uy = sum(math.sin(t[2]) for t in cl)
            un = math.hypot(ux, uy) or 1.0
            ux, uy = ux / un, uy / un
            best = min(cl, key=lambda t: t[1] * ux + t[0] * uy)
            tips.append((best[0], best[1], ux, uy))

        pairs: list[tuple[float, float, int, int]] = []
        for i in range(len(tips)):
            y1, x1, ux1, uy1 = tips[i]
            for j in range(i + 1, len(tips)):
                y2, x2, ux2, uy2 = tips[j]
                L = math.hypot(x2 - x1, y2 - y1)
                if L < 16.0:
                    continue
                dx, dy = (x2 - x1) / L, (y2 - y1) / L
                if (dx * ux1 + dy * uy1) < 0.80 or (-dx * ux2 - dy * uy2) < 0.80:
                    continue
                steps = int(L)
                hits = 0
                for s in range(steps + 1):
                    sx = int(round(x1 + dx * s))
                    sy = int(round(y1 + dy * s))
                    if any((sy + oy, sx + ox) in pt_set for oy in (-1, 0, 1) for ox in (-1, 0, 1)):
                        hits += 1
                cov = hits / (steps + 1)
                if cov >= 0.90:
                    pairs.append((cov, L, i, j))
        pairs.sort(reverse=True)
        used_t: set[int] = set()
        for _cov, _L, i, j in pairs:
            if i in used_t or j in used_t:
                continue
            used_t.add(i)
            used_t.add(j)
            p1 = (float(tips[i][1]), float(tips[i][0]))
            p2 = (float(tips[j][1]), float(tips[j][0]))
            arr = _make_straight_arrow(p1, p2, known_tail=False)
            if arr is not None:
                found.append(arr)
                L = max(1.0, _dist(p1, p2))
                dx, dy = (p2[0] - p1[0]) / L, (p2[1] - p1[1]) / L
                for s in range(int(L) + 1):
                    sx = int(round(p1[0] + dx * s))
                    sy = int(round(p1[1] + dy * s))
                    covered[max(0, sy - 3) : min(h, sy + 4), max(0, sx - 3) : min(w, sx + 4)] = True

    # Phase 3: If a long curved arc (like `\phi` in p165_i01) still remains uncovered, peel its CCs
    rem_mask = np.zeros((h, w), dtype=bool)
    rem_count = 0
    for py, px in comp.pts:
        if not covered[py, px]:
            rem_mask[py, px] = True
            rem_count += 1
    if rem_count >= 24 and found:
        for rc in _extract_ccs(rem_mask):
            if len(rc.pts) >= 20:
                _ru, _rv, rpath = _geodesic_endpoints(rc.pts)
                rarr = _make_arrow_from_path(rpath, pt_set)
                if rarr is not None:
                    found.append(rarr)

    return found if len(found) >= 2 else None


def _parse_solid_arrows(comp: _Comp, ink: np.ndarray, depth: int = 0) -> list[_RArrow]:
    """Parse a large connected component into 1 straight/curved arrow, decompose crossing straight
    arrows, or split touching V/L-joined straight arrows (e.g. pullback arrowheads touching at a vertex)."""
    if len(comp.pts) < 10:
        return []
    if depth == 0:
        crossed = _decompose_crossing_arrows(comp, ink)
        if crossed:
            return crossed
    u, v, path = _geodesic_endpoints(comp.pts)
    pt_set = set(comp.pts)
    max_d, k_corner, _signed = _max_perp_dev(path)

    # Check if two straight arrows meet at a sharp corner k_corner!
    if depth < 2 and max_d >= 6.0 and 10 <= k_corner <= len(path) - 10:
        left_path = path[: k_corner + 1]
        right_path = path[k_corner:]
        d_left, _, _ = _max_perp_dev(left_path)
        d_right, _, _ = _max_perp_dev(right_path)
        l_len = _dist((float(left_path[0][1]), float(left_path[0][0])), (float(left_path[-1][1]), float(left_path[-1][0])))
        r_len = _dist((float(right_path[0][1]), float(right_path[0][0])), (float(right_path[-1][1]), float(right_path[-1][0])))
        # If both arms are straight (or one is straight and the other is long), split at the corner!
        if l_len >= 14.0 and r_len >= 14.0 and (d_left <= 5.5 and d_right <= 5.5):
            # Check if the corner itself is the arrowhead junction (high pixel density at corner)
            a1 = _make_arrow_from_path(left_path, pt_set)
            a2 = _make_arrow_from_path(right_path, pt_set)
            res: list[_RArrow] = []
            if a1 is not None:
                res.append(a1)
            if a2 is not None:
                res.append(a2)
            if res:
                return res

    single = _make_arrow_from_path(path, pt_set)
    return [single] if single is not None else []


def _assemble_dashed_arrows(
    dash_comps: list[_Comp],
    head_comps: list[_Comp],
    free_dots: list[_Comp],
) -> tuple[list[_RArrow], set[int]]:
    """Group collinear dash/dot + arrowhead components into dashed _RArrow edges."""
    candidates: list[tuple[int, _Comp, str]] = []
    for c in dash_comps:
        candidates.append((id(c), c, c.spec.kind if c.spec else "dash_h"))
    for c in head_comps:
        candidates.append((id(c), c, "head"))
    for c in free_dots:
        candidates.append((id(c), c, "dot"))

    if not candidates:
        return [], set()

    # Spatial proximity graph between dash/dot/head pieces (within 13px)
    n = len(candidates)
    adj: list[list[int]] = [[] for _ in range(n)]
    for i in range(n):
        ci = candidates[i][1]
        for j in range(i + 1, n):
            cj = candidates[j][1]
            # Distance between bounding boxes
            dx = max(0, max(ci.x0 - cj.x1, cj.x0 - ci.x1))
            dy = max(0, max(ci.y0 - cj.y1, cj.y0 - ci.y1))
            if math.hypot(dx, dy) <= 13.0:
                # Prevent mixing perpendicular pure horiz & vert dashes unless one is a head/dot
                ki, kj = candidates[i][2], candidates[j][2]
                if (ki == "dash_h" and kj == "dash_v") or (ki == "dash_v" and kj == "dash_h"):
                    continue
                adj[i].append(j)
                adj[j].append(i)

    vis = [False] * n
    arrows: list[_RArrow] = []
    used_ids: set[int] = set()

    for i in range(n):
        if vis[i]:
            continue
        comp_idxs: list[int] = []
        st = [i]
        vis[i] = True
        while st:
            cur = st.pop()
            comp_idxs.append(cur)
            for nb in adj[cur]:
                if not vis[nb]:
                    vis[nb] = True
                    st.append(nb)

        group = [candidates[k] for k in comp_idxs]
        has_head = any(k == "head" for _, _, k in group)
        dash_cnt = sum(1 for _, _, k in group if k in ("dash_h", "dash_v", "dash_d", "dot"))
        # Require >= 4 dashes/dots when no arrowhead is present (avoids turning a 2-bar `=` into a dashed arrow!),
        # or >= 2 pieces with an explicit arrowhead.
        if not (dash_cnt >= 4 or (has_head and dash_cnt >= 1)):
            continue

        all_pts = [pt for _, c, _ in group for pt in c.pts]
        xs = [p[1] for p in all_pts]
        ys = [p[0] for p in all_pts]
        span = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
        if span < (14.0 if has_head else 18.0):
            continue

        # Find two farthest centers among group components
        centers = [(c.cx, c.cy) for _, c, _ in group]
        p1, p2 = centers[0], centers[0]
        best_d = -1.0
        for a in range(len(centers)):
            for b in range(a + 1, len(centers)):
                d = _dist(centers[a], centers[b])
                if d > best_d:
                    best_d = d
                    p1, p2 = centers[a], centers[b]

        # Determine head end from explicit `head` component or denser end
        heads_in_grp = [c for _, c, k in group if k == "head"]
        if heads_in_grp:
            hc = (heads_in_grp[0].cx, heads_in_grp[0].cy)
            if _dist(hc, p1) < _dist(hc, p2):
                tail, head = p2, p1
            else:
                tail, head = p1, p2
        else:
            # Check mass near p1 vs p2
            m1 = sum(len(c.pts) for _, c, _ in group if _dist((c.cx, c.cy), p1) <= 10.0)
            m2 = sum(len(c.pts) for _, c, _ in group if _dist((c.cx, c.cy), p2) <= 10.0)
            tail, head = (p2, p1) if m1 > m2 else (p1, p2)

        # Check bend for curved dashed arrows!
        bend = ""
        chord = _dist(tail, head)
        vx, vy = head[0] - tail[0], head[1] - tail[1]
        max_dev = 0.0
        signed_max = 0.0
        for cx, cy in centers:
            sp = (vx * (cy - tail[1]) - vy * (cx - tail[0])) / (chord + 1e-6)
            if abs(sp) > max_dev:
                max_dev = abs(sp)
                signed_max = sp
        if chord > 20.0 and max_dev / chord >= 0.14 and max_dev >= 6.0:
            bend = "bend left" if signed_max < 0 else "bend right"

        bb = BBox(float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys)))
        # Order dash centers along tail->head projection so polyline distance tracks curved dashed arrows
        ordered_pts = sorted(
            centers,
            key=lambda p: (p[0] - tail[0]) * vx + (p[1] - tail[1]) * vy,
        )
        arrows.append(
            _RArrow(
                tail=tail,
                head=head,
                dashed=True,
                bend=bend,
                has_true_head=has_head,
                pts_bbox=bb,
                path_pts=ordered_pts,
            )
        )
        for cid, _, _ in group:
            used_ids.add(cid)

    return arrows, used_ids


def _format_token_latex(glyphs: list[_RGlyph]) -> str:
    """Convert a cluster of recognized bitmap glyphs into clean LaTeX math (with sub/superscripts)."""
    gs = sorted(glyphs, key=lambda g: (round(g.x0, 1), g.y0))
    if not gs:
        return ""

    # Handle `t_{G(...)}` (terminal object in fiber `G(...)`), where the long subscript `G(...)`
    # outnumbers the single base glyph `t` and would otherwise invert the dominant baseline.
    if (
        len(gs) >= 5
        and gs[0].latex == "t"
        and gs[1].latex == "G"
        and gs[2].latex == "("
        and (gs[1].y1 - gs[0].y1) >= 4.0
    ):
        depth = 0
        close_i: int | None = None
        for idx_p in range(2, len(gs)):
            lt = gs[idx_p].latex
            depth += lt.count("(") - lt.count(")")
            if depth <= 0:
                close_i = idx_p
                break
        if close_i is not None and close_i >= 3:
            sub_tex = _format_token_latex(gs[1 : close_i + 1])
            rest_tex = _format_token_latex(gs[close_i + 1 :]) if close_i + 1 < len(gs) else ""
            return f"t_{{{sub_tex}}}{rest_tex}"

    # Determine dominant baseline `y1` (bottom of non-descender/non-delimiter glyphs)
    # Descenders (`g`, `p`, `q`, `y`, `j`, `\rho`, `\psi`, `\delta`, `\eta`, `\mu`, `\gamma`, `\xi`) hang ~2-3px below baseline.
    _DESCENDERS = {"g", "p", "q", "y", "j", r"\rho", r"\psi", r"\delta", r"\eta", r"\mu", r"\gamma", r"\xi", r"\phi"}
    _TALL_DELIMS = {"(", ")", "[", "]", r"\{", r"\}", r"\lceil"}

    eff_y1s: list[tuple[float, float]] = []  # (eff_y1, x0)
    for g in gs:
        if g.latex in _TALL_DELIMS or g.kind == "comma_or_prime" or g.latex in (r"\circ", "*", "-", "+"):
            continue
        ey = g.y1 - 2.0 if g.latex in _DESCENDERS else g.y1
        eff_y1s.append((ey, g.x0))

    if eff_y1s:
        leftmost_x = min(x for _, x in eff_y1s)
        bins: dict[float, list[float]] = {}
        for ey, x in eff_y1s:
            b = round(ey / 2.0) * 2.0
            bins.setdefault(b, []).append(x)
        anchor_y1 = max(
            bins.items(),
            key=lambda kv: (len(kv[1]), 1 if any(abs(x - leftmost_x) <= 2.0 for x in kv[1]) else 0, -kv[0]),
        )[0]
    else:
        anchor_y1 = max(g.y1 for g in gs)

    out: list[str] = []
    i = 0
    while i < len(gs):
        g = gs[i]
        # Resolve comma vs prime contextually using y-position relative to anchor_y1 (or preceding subscript's y1)
        tok = g.latex
        if g.kind == "comma_or_prime":
            # Comma inside `[,]` or before `!` in `(... , !)` is always a comma, never a prime
            if (i > 0 and gs[i - 1].latex == "[" and i + 1 < len(gs) and gs[i + 1].latex == "]") or (
                i + 1 < len(gs) and gs[i + 1].latex == "!"
            ):
                tok = ","
            else:
                ref_y1 = anchor_y1
                if i > 0 and (gs[i - 1].y1 - anchor_y1) >= 2.0:
                    ref_y1 = gs[i - 1].y1
                tok = "'" if (ref_y1 - g.y1) >= 2.2 else ","
            role = "main"
        elif tok in _TALL_DELIMS or tok in (r"\circ", r"\times", r"\otimes", r"\to", r"\cong", r"\Rightarrow", r"\Leftrightarrow", "+", "=", "!"):
            role = "main"
        else:
            ey = g.y1 - 2.0 if tok in _DESCENDERS else g.y1
            dy = ey - anchor_y1
            if i > 0 and dy >= 2.2:
                role = "sub"
            elif i > 0 and dy <= -2.4:
                role = "sup"
            else:
                role = "main"

        if role == "main":
            if out and out[-1].startswith("\\") and tok and tok[0].isalpha():
                out.append(" ")
            out.append(tok)
            i += 1
        else:
            s_toks: list[str] = []
            while i < len(gs):
                gi = gs[i]
                ti = gi.latex
                if gi.kind == "comma_or_prime":
                    ri = "main"
                elif ti in _TALL_DELIMS or ti in (r"\circ", r"\times", r"\otimes", r"\to", r"\cong", r"\Rightarrow", "+", "=", "!"):
                    ri = "main"
                else:
                    eyi = gi.y1 - 2.0 if ti in _DESCENDERS else gi.y1
                    dyi = eyi - anchor_y1
                    ri = "sub" if dyi >= 2.2 else ("sup" if dyi <= -2.4 else "main")
                if ri != role:
                    break
                if s_toks and s_toks[-1].startswith("\\") and ti and ti[0].isalpha():
                    s_toks.append(" ")
                s_toks.append(ti)
                i += 1
            body = "".join(s_toks).strip()
            if body:
                op = "_" if role == "sub" else "^"
                if not out:
                    out.append("{}")
                elif out[-1].endswith("'") or out[-1].endswith("}") and (len(out) >= 2 and out[-1].startswith(("_", "^"))):
                    out[-1] = "{" + out[-1] + "}"
                out.append(f"{op}{{{body}}}")

    res = "".join(out).strip()
    # Replace ASCII `x` (and pullback `x_{b}` / `x_{0}`) between math operands with `\times`
    # BEFORE inserting `\mathrm`/`\text` (runs multiple passes for chained products like `A^{A}xXxX` or `Xx_{0}c_{1}x_{0}c_{1}`)
    import re

    _x_prod_re = re.compile(
        r"((?:\\(?:id|Delta|Pi|Sigma|eta|tau|sigma|rho|varphi|gamma|alpha|beta|fst|snd)|(?<![\\A-Za-z])[A-Za-z]|[0-9]|\}|\)|'))\s*x(?=(?:_\{[^}]+\})?[A-Za-z0-9\(\{\\])"
    )
    for _ in range(3):
        res = _x_prod_re.sub(r"\1\\times ", res)
    res = res.replace(r"\times _{", r"\times_{")
    # Clean double-wrapped lifting superscript `a^{^{\circ}}` -> `a^{\circ}` and trailing unary `a\circ` -> `a^{\circ}`
    res = res.replace(r"^{^{\circ}}", r"^{\circ}")
    res = re.sub(r"([a-zA-Z])\\circ(?=$|[\],)])", r"\1^{\\circ}", res)
    # Fix double-scripts like `a'^{b}` or `a_{b}_{c}`
    res = re.sub(r"([A-Za-z0-9\}\)])'([_^]\{)", r"{\1'}\2", res)
    res = re.sub(r"(_\{[^{}]*\})(_\{)", r"{\1}\2", res)
    res = re.sub(r"(\^\{[^{}]*\})(\^\{)", r"{\1}\2", res)
    # Fix `\Delta_{0\times\mathrm{id}}` -> `\Delta_{0}\times\mathrm{id}` (when kerning pair `0\times id` is lowered)
    res = res.replace(r"_{0\times\mathrm{id}}", r"_{0}\times\mathrm{id}")
    # Normalize `[,]0` -> `[,]_{0}` and `\mathrm{id}\Omega` -> `\mathrm{id}_{\Omega}`
    res = res.replace("[,]0", "[,]_{0}").replace(r"\mathrm{id}\Omega", r"\mathrm{id}_{\Omega}")
    # Tidy common multi-letter math identifiers in diagrams
    for raw_w, tex_w in (
        ("eval", r"\mathrm{eval}"),
        ("Eval", r"\mathrm{Eval}"),
        ("Diag", r"\mathrm{Diag}"),
        ("proj", r"\mathrm{proj}"),
        ("false", r"\mathrm{false}"),
        ("fst", r"\mathrm{fst}"),
        ("snd", r"\mathrm{snd}"),
        ("dom", r"\mathrm{dom}"),
        ("cod", r"\mathrm{cod}"),
        ("iso", r"\mathrm{iso}"),
        ("Obj", r"\mathrm{Obj}"),
        ("Mor", r"\mathrm{Mor}"),
    ):
        res = res.replace(raw_w, tex_w)
    # Wrap standalone `in` before bold category (`in\mathbf{C}`) cleanly with math spacing
    res = re.sub(r"(?<=.)(?<!\\)\bin(?=\\mathbf\{)", r"\\text{ in }", res)
    res = re.sub(r"^\bin(?=\\mathbf\{)", r"\\text{ in }", res)
    res = re.sub(r"(?<!\\)\bin(?=_\{)", r"\\mathrm{in}", res)
    # Format `edgeofD` (in `\Pi(D_j / f_e : D_i \to D_j edge of D)`) cleanly as text
    res = res.replace("edgeofD", r"\text{ edge of } D")
    return res


def _cluster_1d(values: list[float], tol: float) -> list[float]:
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


def parse_raster_diagram(doc: pymupdf.Document, image: RasterImage) -> RasterDiagramResult:
    """Attempt deterministic pixel-exact reconstruction of an embedded 1-bit bitmap into editable tikz-cd."""
    ext = doc.extract_image(image.xref)
    im = Image.open(io.BytesIO(ext["image"])).convert("L")
    arr = np.array(im)
    ink = (arr >= 128) if (arr < 128).mean() > 0.5 else (arr < 128)

    comps = _extract_ccs(ink)
    if not comps:
        return RasterDiagramResult(image.image_id, image.page, False, reason="empty_bitmap")

    # Step 1: Classify every connected component
    solid_arrows: list[_RArrow] = []
    dash_comps: list[_Comp] = []
    head_comps: list[_Comp] = []
    dot_comps: list[_Comp] = []
    glyph_comps: list[_Comp] = []
    unrecognized = 0

    for c in comps:
        sub = np.zeros((c.h, c.w), dtype=np.uint8)
        for py, px in c.pts:
            sub[py - c.y0, px - c.x0] = 1
        hsh = hash_bitmap(sub)
        spec = MAC_BITMAP_FONT.get(hsh)
        if spec is not None:
            c.spec = spec
            if spec.kind == "dot":
                dot_comps.append(c)
            elif spec.kind in ("dash_h", "dash_v", "dash_d"):
                dash_comps.append(c)
            elif spec.kind == "head":
                head_comps.append(c)
            else:
                glyph_comps.append(c)
            continue

        # Not in QuickDraw font table -> test as solid straight/curved/V-joined arrow(s)
        if c.w >= 14 or c.h >= 14:
            parsed_arrs = _parse_solid_arrows(c, ink)
            if parsed_arrs:
                solid_arrows.extend(parsed_arrs)
                continue

        unrecognized += 1

    # Strict confidence gate: zero unrecognized glyphs/components allowed!
    if unrecognized > 0:
        return RasterDiagramResult(
            image.image_id,
            image.page,
            False,
            unrecognized_components=unrecognized,
            reason=f"unrecognized_components={unrecognized}",
        )

    # Step 2: Pair 1x1 dots with `i_stem`/`j_stem`/`one_or_i` (above), `m` left leg (`in`), and `!` (below)!
    used_dot_ids: set[int] = set()
    used_dash_as_bang: set[int] = set()
    rglyphs: list[_RGlyph] = []
    for gc in glyph_comps:
        assert gc.spec is not None
        y0 = float(gc.y0)
        tex = gc.spec.latex
        if gc.spec.kind in ("i_stem", "j_stem", "one_or_i"):
            for dc in dot_comps:
                if id(dc) in used_dot_ids:
                    continue
                if abs(dc.cx - gc.cx) <= 2.5 and 0.5 <= (gc.y0 - dc.y1) <= 4.5:
                    used_dot_ids.add(id(dc))
                    y0 = float(dc.y0)
                    if gc.spec.kind == "one_or_i":
                        tex = "i"
                    break
        elif tex == "m":
            # In QuickDraw 72dpi, touching `i` + `n` has the exact same stem bitmap as `m`,
            # distinguished by a 1x1 dot directly above its leftmost stem!
            for dc in dot_comps:
                if id(dc) in used_dot_ids:
                    continue
                if gc.x0 - 1.0 <= dc.cx <= gc.x0 + 3.5 and 0.5 <= (gc.y0 - dc.y1) <= 4.5:
                    used_dot_ids.add(id(dc))
                    y0 = float(dc.y0)
                    tex = "in"
                    break
        elif tex == "!":
            for dc in dot_comps:
                if id(dc) in used_dot_ids:
                    continue
                if abs(dc.cx - gc.cx) <= 2.0 and 0.5 <= (dc.y0 - gc.y1) <= 3.5:
                    used_dot_ids.add(id(dc))
                    break
        rglyphs.append(_RGlyph(float(gc.x0), y0, float(gc.x1), float(gc.y1), tex, gc.spec.kind))

    # Check vertical dashes (`1x6`, `1x4`) with a 1x1 dot directly below -> `!` (unique arrow to terminal object!)
    for dc_v in dash_comps:
        if dc_v.spec is not None and dc_v.spec.kind == "dash_v" and 4 <= dc_v.h <= 7:
            for dot in dot_comps:
                if id(dot) in used_dot_ids:
                    continue
                if abs(dot.cx - dc_v.cx) <= 1.5 and 0.5 <= (dot.y0 - dc_v.y1) <= 3.0:
                    used_dot_ids.add(id(dot))
                    used_dash_as_bang.add(id(dc_v))
                    rglyphs.append(_RGlyph(float(dc_v.x0), float(dc_v.y0), float(dc_v.x1), float(dot.y1), "!", "glyph"))
                    break

    rem_dash_comps = [c for c in dash_comps if id(c) not in used_dash_as_bang]
    free_dots = [dc for dc in dot_comps if id(dc) not in used_dot_ids]

    # Step 2b: Pair vertically stacked 1x1 free dots (`2..6px` apart, same x) into `:` (colon, e.g. `f_e : D_i -> D_j`)
    used_colon_dots: set[int] = set()
    for ia, da in enumerate(free_dots):
        if id(da) in used_colon_dots:
            continue
        for db in free_dots[ia + 1 :]:
            if id(db) in used_colon_dots:
                continue
            if abs(da.cx - db.cx) <= 1.5 and 2.0 <= abs(da.cy - db.cy) <= 6.0:
                # Confirm a text glyph sits closely to the left or right (so we don't eat vertical dotted arrows)
                cy_mid = 0.5 * (da.cy + db.cy)
                cx_mid = 0.5 * (da.cx + db.cx)
                near_glyph = any(
                    abs(rg.bbox.cy - cy_mid) <= 7.0
                    and min(abs(cx_mid - rg.x1), abs(rg.x0 - cx_mid)) <= 6.0
                    for rg in rglyphs
                )
                if near_glyph:
                    used_colon_dots.add(id(da))
                    used_colon_dots.add(id(db))
                    rglyphs.append(
                        _RGlyph(
                            float(min(da.x0, db.x0)),
                            float(min(da.y0, db.y0)),
                            float(max(da.x1, db.x1)),
                            float(max(da.y1, db.y1)),
                            ":",
                            "glyph",
                        )
                    )
                    break
    if used_colon_dots:
        free_dots = [dc for dc in free_dots if id(dc) not in used_colon_dots]

    # Step 3: Assemble dashed/dotted arrows from remaining dash_comps + head_comps + free_dots.
    # Also treat any `\leftarrow` / `\to` glyph immediately aligned with a horizontal dash component
    # (e.g. `p252_i01` bottom dashed arrow `h`) as a dashed-arrow head rather than a text glyph.
    dashed_head_glyph_idxs: set[int] = set()
    extra_heads: list[_Comp] = []
    for ri, rg in enumerate(rglyphs):
        if rg.latex not in (r"\leftarrow", r"\to"):
            continue
        near_h_dash = any(
            dc.spec is not None
            and dc.spec.kind == "dash_h"
            and abs(dc.cy - rg.bbox.cy) <= 4.0
            and 0.0 <= min(abs(dc.x0 - rg.x1), abs(rg.x0 - dc.x1)) <= 12.0
            for dc in rem_dash_comps
        )
        if near_h_dash:
            dashed_head_glyph_idxs.add(ri)
            extra_heads.append(
                _Comp(
                    int(rg.x0),
                    int(rg.y0),
                    int(rg.x1),
                    int(rg.y1),
                    [(int(rg.bbox.cy), int(rg.bbox.cx))],
                    BitmapGlyphSpec("head", ""),
                )
            )
    if dashed_head_glyph_idxs:
        rglyphs = [rg for ri, rg in enumerate(rglyphs) if ri not in dashed_head_glyph_idxs]

    dashed_arrows, used_dash_ids = _assemble_dashed_arrows(rem_dash_comps, head_comps + extra_heads, free_dots)

    # Any remaining horizontal dashes not absorbed into a dashed arrow:
    # Pair stacked parallel horizontal bars (`2..5px` apart, same x) into `=`!
    rem_horiz = [
        c for c in rem_dash_comps
        if id(c) not in used_dash_ids and c.spec is not None and c.spec.kind == "dash_h" and c.w <= 9
    ]
    used_eq_dash: set[int] = set()
    for ia, ca in enumerate(rem_horiz):
        if id(ca) in used_eq_dash:
            continue
        for cb in rem_horiz[ia + 1 :]:
            if id(cb) in used_eq_dash:
                continue
            if abs(ca.cx - cb.cx) <= 2.5 and 1.5 <= abs(ca.cy - cb.cy) <= 5.0:
                used_eq_dash.add(id(ca))
                used_eq_dash.add(id(cb))
                rglyphs.append(
                    _RGlyph(
                        float(min(ca.x0, cb.x0)),
                        float(min(ca.y0, cb.y0)),
                        float(max(ca.x1, cb.x1)),
                        float(max(ca.y1, cb.y1)),
                        "=",
                        "glyph",
                    )
                )
                break
    # Fuse `\sim` stacked directly above `=` into `\cong`!
    fused_sim_idxs: set[int] = set()
    for eq_rg in rglyphs:
        if eq_rg.latex != "=":
            continue
        for si, sim_rg in enumerate(rglyphs):
            if si in fused_sim_idxs or sim_rg.latex != r"\sim":
                continue
            if abs(sim_rg.bbox.cx - eq_rg.bbox.cx) <= 2.5 and 0.5 <= (eq_rg.y0 - sim_rg.y1) <= 4.5:
                fused_sim_idxs.add(si)
                eq_rg.x0 = min(eq_rg.x0, sim_rg.x0)
                eq_rg.y0 = min(eq_rg.y0, sim_rg.y0)
                eq_rg.x1 = max(eq_rg.x1, sim_rg.x1)
                eq_rg.y1 = max(eq_rg.y1, sim_rg.y1)
                eq_rg.latex = r"\cong"
                break
    if fused_sim_idxs:
        rglyphs = [rg for idx_r, rg in enumerate(rglyphs) if idx_r not in fused_sim_idxs]
    # Group collinear horizontal runs of `3+` small remaining dashes (e.g. `.......` in p137/p138) into `\cdots`!
    leftover_h = [
        c
        for c in rem_dash_comps
        if id(c) not in used_dash_ids and id(c) not in used_eq_dash and c.spec is not None and c.spec.kind == "dash_h" and c.w <= 7
    ]
    used_dots_dash: set[int] = set()
    lh_sorted = sorted(leftover_h, key=lambda c: (round(c.cy / 3.0), c.x0))
    lh_vis = [False] * len(lh_sorted)
    for i_lh in range(len(lh_sorted)):
        if lh_vis[i_lh]:
            continue
        run = [lh_sorted[i_lh]]
        lh_vis[i_lh] = True
        for j_lh in range(i_lh + 1, len(lh_sorted)):
            if lh_vis[j_lh]:
                continue
            cj = lh_sorted[j_lh]
            if abs(cj.cy - run[-1].cy) <= 2.5 and 0 <= (cj.x0 - run[-1].x1) <= 6.0:
                run.append(cj)
                lh_vis[j_lh] = True
        if len(run) >= 3:
            for c_r in run:
                used_dots_dash.add(id(c_r))
            rglyphs.append(
                _RGlyph(
                    float(min(c.x0 for c in run)),
                    float(min(c.y0 for c in run)),
                    float(max(c.x1 for c in run)),
                    float(max(c.y1 for c in run)),
                    r"\cdots",
                    "glyph",
                )
            )
    for c in rem_dash_comps:
        if id(c) not in used_dash_ids and id(c) not in used_eq_dash and id(c) not in used_dots_dash and c.spec is not None:
            if c.spec.kind == "dash_h" and c.w <= 7:
                rglyphs.append(_RGlyph(float(c.x0), float(c.y0), float(c.x1), float(c.y1), "-", "glyph"))
            elif c.spec.latex == "'" or (c.w <= 2 and c.h <= 3):
                rglyphs.append(_RGlyph(float(c.x0), float(c.y0), float(c.x1), float(c.y1), "'", "comma_or_prime"))
            elif c.spec.kind == "dash_v" and c.h >= 6:
                rglyphs.append(_RGlyph(float(c.x0), float(c.y0), float(c.x1), float(c.y1), "|", "glyph"))

    # Pair adjacent undirected horizontal lines (distance 2..5px) into `=` equality arrows, drop stray noise
    all_arrows: list[_RArrow] = []
    eq_used: set[int] = set()
    for idx_a, a in enumerate(solid_arrows):
        if idx_a in eq_used:
            continue
        if a.is_equals:
            partner = None
            for idx_b, b in enumerate(solid_arrows):
                if idx_b <= idx_a or idx_b in eq_used or not b.is_equals:
                    continue
                if abs(a.bbox.cx - b.bbox.cx) <= 4.0 and 1.5 <= abs(a.bbox.cy - b.bbox.cy) <= 6.0:
                    partner = idx_b
                    break
            if partner is not None:
                eq_used.add(partner)
                b = solid_arrows[partner]
                my = (a.bbox.cy + b.bbox.cy) * 0.5
                t_pt = (min(a.bbox.x0, b.bbox.x0), my)
                h_pt = (max(a.bbox.x1, b.bbox.x1), my)
                all_arrows.append(
                    _RArrow(
                        tail=t_pt,
                        head=h_pt,
                        is_equals=True,
                        is_single_shaft=False,
                        pts_bbox=a.bbox.union(b.bbox),
                        path_pts=[t_pt, h_pt],
                    )
                )
                continue
        all_arrows.append(a)
    all_arrows.extend(dashed_arrows)

    # Step 3b: Fuse `\to` / `\leftarrow` arrowhead glyphs touching a single horizontal shaft,
    # and `\downarrow` / `\uparrow` arrowhead glyphs touching a single vertical shaft (e.g. p170/p171).
    absorbed_rg_idxs: set[int] = set()
    for a in all_arrows:
        if not (a.is_equals and a.is_single_shaft):
            continue
        if abs(a.tail[1] - a.head[1]) <= 4.0:
            x_lo = min(a.tail[0], a.head[0])
            x_hi = max(a.tail[0], a.head[0])
            ym = (a.tail[1] + a.head[1]) * 0.5
            for ri, rg in enumerate(rglyphs):
                if ri in absorbed_rg_idxs or rg.latex not in (r"\to", r"\leftarrow"):
                    continue
                if abs(rg.bbox.cy - ym) <= 6.0:
                    if abs(rg.x0 - x_hi) <= 7.0 or abs(rg.bbox.cx - x_hi) <= 7.0:
                        absorbed_rg_idxs.add(ri)
                        a.tail = (x_lo, ym)
                        a.head = (rg.x1, ym)
                        a.is_equals = False
                        a.is_single_shaft = False
                        a.has_true_head = True
                        a.path_pts = [a.tail, a.head]
                        break
                    if abs(rg.x1 - x_lo) <= 7.0 or abs(rg.bbox.cx - x_lo) <= 7.0:
                        absorbed_rg_idxs.add(ri)
                        a.tail = (x_hi, ym)
                        a.head = (rg.x0, ym)
                        a.is_equals = False
                        a.is_single_shaft = False
                        a.has_true_head = True
                        a.path_pts = [a.tail, a.head]
                        break
        elif abs(a.tail[0] - a.head[0]) <= 4.0:
            y_lo = min(a.tail[1], a.head[1])
            y_hi = max(a.tail[1], a.head[1])
            xm = (a.tail[0] + a.head[0]) * 0.5
            for ri, rg in enumerate(rglyphs):
                if ri in absorbed_rg_idxs or rg.latex not in (r"\downarrow", r"\uparrow"):
                    continue
                if abs(rg.bbox.cx - xm) <= 6.0:
                    if rg.latex == r"\downarrow" and 0.0 <= (rg.y0 - y_hi) <= 50.0:
                        absorbed_rg_idxs.add(ri)
                        # Also absorb any short collinear `|` shaft segment sitting between y_hi and rg.y0
                        for rj, rj_g in enumerate(rglyphs):
                            if (
                                rj not in absorbed_rg_idxs
                                and rj_g.latex == "|"
                                and abs(rj_g.bbox.cx - xm) <= 5.0
                                and y_hi - 2.0 <= rj_g.y0
                                and rj_g.y1 <= rg.y1 + 2.0
                            ):
                                absorbed_rg_idxs.add(rj)
                        a.tail = (xm, y_lo)
                        a.head = (xm, rg.y1)
                        a.is_equals = False
                        a.is_single_shaft = False
                        a.has_true_head = True
                        a.pts_bbox = a.pts_bbox.union(rg.bbox)
                        a.path_pts = [a.tail, a.head]
                        break
                    if rg.latex == r"\uparrow" and 0.0 <= (y_lo - rg.y1) <= 50.0:
                        absorbed_rg_idxs.add(ri)
                        a.tail = (xm, y_hi)
                        a.head = (xm, rg.y0)
                        a.is_equals = False
                        a.is_single_shaft = False
                        a.has_true_head = True
                        a.pts_bbox = a.pts_bbox.union(rg.bbox)
                        a.path_pts = [a.tail, a.head]
                        break
    if absorbed_rg_idxs:
        rglyphs = [rg for ri, rg in enumerate(rglyphs) if ri not in absorbed_rg_idxs]

    if not all_arrows or len(rglyphs) < 2:
        return RasterDiagramResult(
            image.image_id, image.page, False, reason=f"insufficient_structure(arrows={len(all_arrows)},glyphs={len(rglyphs)})"
        )

    # Step 4: Group text glyphs into discrete node/edge-label tokens
    n_g = len(rglyphs)
    g_vis = [False] * n_g
    token_groups: list[list[_RGlyph]] = []
    for i in range(n_g):
        if g_vis[i]:
            continue
        comp: list[_RGlyph] = []
        st = [i]
        g_vis[i] = True
        while st:
            cur = st.pop()
            comp.append(rglyphs[cur])
            b1 = rglyphs[cur].bbox
            for j in range(n_g):
                if g_vis[j]:
                    continue
                b2 = rglyphs[j].bbox
                h_gap = max(0.0, max(b1.x0 - b2.x1, b2.x0 - b1.x1))
                same_band = abs(b1.cy - b2.cy) <= (10.5 if h_gap <= 3.5 else 7.5)
                # Inline binary/relation operators (`\to`, `\cong`, etc.) inside compound node formulas
                # occasionally carry 7–8.5px of QuickDraw padding (e.g. `(\forall_0 \circ fst \to eval)`).
                max_h_gap = (
                    9.0
                    if (
                        rglyphs[cur].latex in (r"\to", r"\cong", r"\Leftrightarrow")
                        or rglyphs[j].latex in (r"\to", r"\cong", r"\Leftrightarrow")
                    )
                    else 6.5
                )
                if same_band and h_gap <= max_h_gap:
                    # Do not merge across a straight vertical arrow shaft separating two tokens
                    gap_x0, gap_x1 = min(b1.x1, b2.x1), max(b1.x0, b2.x0)
                    mid_y = (b1.cy + b2.cy) * 0.5
                    blocked = any(
                        not a.bend
                        and abs(a.tail[0] - a.head[0]) <= 3.0
                        and gap_x0 - 1.0 <= a.bbox.cx <= gap_x1 + 1.0
                        and a.bbox.y0 <= mid_y <= a.bbox.y1
                        for a in all_arrows
                    )
                    if not blocked:
                        g_vis[j] = True
                        st.append(j)
        token_groups.append(comp)

    token_boxes = [
        BBox(
            min(g.x0 for g in grp),
            min(g.y0 for g in grp),
            max(g.x1 for g in grp),
            max(g.y1 for g in grp),
        )
        for grp in token_groups
    ]

    # Step 4a: Merge an unbalanced-paren token group (e.g. `\Pi(D_j / f_e :` in p132/p133) with the
    # immediately following same-row token group (`D_i -> D_j edge of D)`) when no vertical arrow separates them.
    merged_paren = True
    while merged_paren:
        merged_paren = False
        for ti in range(len(token_groups)):
            op = sum(g.latex.count("(") for g in token_groups[ti])
            cl_p = sum(g.latex.count(")") for g in token_groups[ti])
            if op <= cl_p:
                continue
            b1 = token_boxes[ti]
            best_tj: int | None = None
            best_gap = 18.0
            for tj in range(len(token_groups)):
                if tj == ti:
                    continue
                b2 = token_boxes[tj]
                if b2.x0 >= b1.x1 - 2.0 and abs(b1.cy - b2.cy) <= 6.5:
                    h_gap = max(0.0, b2.x0 - b1.x1)
                    if h_gap < best_gap:
                        mid_y = 0.5 * (b1.cy + b2.cy)
                        blocked = any(
                            not a.bend
                            and abs(a.tail[0] - a.head[0]) <= 3.0
                            and b1.x1 - 1.0 <= a.bbox.cx <= b2.x0 + 1.0
                            and a.bbox.y0 <= mid_y <= a.bbox.y1
                            for a in all_arrows
                        )
                        if not blocked:
                            best_gap = h_gap
                            best_tj = tj
            if best_tj is not None:
                token_groups[ti] = token_groups[ti] + token_groups[best_tj]
                token_boxes[ti] = b1.union(token_boxes[best_tj])
                token_groups.pop(best_tj)
                token_boxes.pop(best_tj)
                merged_paren = True
                break

    # Step 4b: Fuse arrows broken in two ways common in Classic Mac 72-dpi QuickDraw drawings:
    #   (i) A single headless shaft collinear with a headed arrow across an inline label gap
    #       (e.g. `p020_i02` vertical arrows interrupted by `<p_a,p_b>` / `<q_a,q_b>`).
    #   (ii) Segmented outer curved arcs whose adjacent pieces meet at a floating joint with NO
    #        text token nearby (e.g. `p045_i01` top & bottom curved arrows drawn in 3–5 pieces).
    def _min_tok_dist(pt: tuple[float, float]) -> float:
        return min((_point_to_box_dist(pt, tb) for tb in token_boxes), default=999.0)

    def _recompute_bend(pts: list[tuple[float, float]]) -> str:
        if len(pts) < 3:
            return ""
        int_path = [(int(round(p[1])), int(round(p[0]))) for p in pts]
        md, _k, sd = _max_perp_dev(int_path)
        ch = _dist(pts[0], pts[-1])
        ratio_thr = 0.06 if ch >= 120.0 else 0.11
        if ch > 20.0 and md / ch >= ratio_thr and md >= 5.0:
            return "bend left" if sd < 0 else "bend right"
        return ""

    # (i) Collinear headless shaft + headed arrow (or two aligned vertical shafts across `<DOM,COD>`)
    # separated by an inline label gap (vertical, horizontal, or diagonal like `\tau_{n+1}` in p138_i01)
    fused_inline = True
    while fused_inline:
        fused_inline = False
        for i_s, sa in enumerate(all_arrows):
            is_headless_shaft = (sa.is_equals and sa.is_single_shaft) or (
                not sa.has_true_head and not sa.bend and not sa.dashed
            )
            if not is_headless_shaft:
                continue
            sa_vert = abs(sa.tail[0] - sa.head[0]) <= 3.5
            sa_horiz = abs(sa.tail[1] - sa.head[1]) <= 3.5
            sa_len = _dist(sa.tail, sa.head)
            if sa_len < 10.0:
                continue
            sa_dx = (sa.head[0] - sa.tail[0]) / sa_len
            sa_dy = (sa.head[1] - sa.tail[1]) / sa_len
            best_j: int | None = None
            best_gap = 999.0
            for j_h, hb in enumerate(all_arrows):
                if j_h == i_s:
                    continue
                if hb.is_equals:
                    # Allow fusing two strictly aligned vertical single shafts separated by an inline label
                    # (e.g. `p170_i01` left `<DOM,COD>` arrow where arrowhead touched bottom node)
                    if (
                        sa_vert
                        and hb.is_single_shaft
                        and abs(hb.tail[0] - hb.head[0]) <= 3.5
                        and abs(sa.bbox.cx - hb.bbox.cx) <= 5.0
                    ):
                        gap_v = max(hb.bbox.y0 - sa.bbox.y1, sa.bbox.y0 - hb.bbox.y1)
                        if 4.0 <= gap_v <= 32.0 and gap_v < best_gap:
                            best_gap = gap_v
                            best_j = j_h
                    continue
                if sa_vert and abs(hb.tail[0] - hb.head[0]) <= 3.5 and abs(sa.bbox.cx - hb.bbox.cx) <= 5.0:
                    d1 = abs(sa.tail[1] - hb.tail[1])
                    d2 = abs(sa.head[1] - hb.tail[1])
                    gap = min(d1, d2)
                    outer = sa.head if d1 < d2 else sa.tail
                    if 4.0 <= gap <= 32.0 and (hb.tail[1] - outer[1]) * (hb.head[1] - hb.tail[1]) > 0:
                        if gap < best_gap:
                            best_gap = gap
                            best_j = j_h
                elif sa_horiz and abs(hb.tail[1] - hb.head[1]) <= 3.5 and abs(sa.bbox.cy - hb.bbox.cy) <= 5.0:
                    d1 = abs(sa.tail[0] - hb.tail[0])
                    d2 = abs(sa.head[0] - hb.tail[0])
                    gap = min(d1, d2)
                    outer = sa.head if d1 < d2 else sa.tail
                    if 4.0 <= gap <= 42.0 and (hb.tail[0] - outer[0]) * (hb.head[0] - hb.tail[0]) > 0:
                        if gap < best_gap:
                            best_gap = gap
                            best_j = j_h
                elif not sa_vert and not sa_horiz and not hb.bend:
                    # Collinear diagonal headless shaft + headed diagonal arrow across an inline label
                    hb_len = _dist(hb.tail, hb.head)
                    if hb_len >= 12.0:
                        hb_dx = (hb.head[0] - hb.tail[0]) / hb_len
                        hb_dy = (hb.head[1] - hb.tail[1]) / hb_len
                        if abs(sa_dx * hb_dx + sa_dy * hb_dy) >= 0.96:
                            d1 = _dist(sa.tail, hb.tail)
                            d2 = _dist(sa.head, hb.tail)
                            gap = min(d1, d2)
                            outer = sa.head if d1 < d2 else sa.tail
                            near = sa.tail if d1 < d2 else sa.head
                            # Monotonic direction from outer -> near -> hb.tail -> hb.head & collinear
                            v_gap_x, v_gap_y = hb.tail[0] - near[0], hb.tail[1] - near[1]
                            v_all_x, v_all_y = hb.head[0] - outer[0], hb.head[1] - outer[1]
                            perp = abs((near[0] - hb.tail[0]) * (-hb_dy) + (near[1] - hb.tail[1]) * hb_dx)
                            if (
                                4.0 <= gap <= 45.0
                                and perp <= 5.5
                                and (v_gap_x * hb_dx + v_gap_y * hb_dy) > 0
                                and (v_all_x * hb_dx + v_all_y * hb_dy) > hb_len + sa_len * 0.5
                                and gap < best_gap
                            ):
                                best_gap = gap
                                best_j = j_h
            if best_j is not None:
                hb = all_arrows[best_j]
                if hb.is_equals:
                    xm = 0.5 * (sa.bbox.cx + hb.bbox.cx)
                    y_top = min(sa.bbox.y0, hb.bbox.y0)
                    y_bot = max(sa.bbox.y1, hb.bbox.y1)
                    hb.tail = (xm, y_top)
                    hb.head = (xm, y_bot)
                    hb.is_equals = False
                    hb.is_single_shaft = False
                    hb.has_true_head = True
                    hb.path_pts = [hb.tail, hb.head]
                    hb.pts_bbox = hb.pts_bbox.union(sa.pts_bbox)
                else:
                    d1 = _dist(sa.tail, hb.tail)
                    d2 = _dist(sa.head, hb.tail)
                    outer = sa.head if d1 < d2 else sa.tail
                    merged_pts = [outer, hb.tail] + (hb.path_pts[1:] if len(hb.path_pts) >= 2 else [hb.head])
                    hb.tail = outer
                    hb.path_pts = merged_pts
                    hb.pts_bbox = hb.pts_bbox.union(sa.pts_bbox)
                all_arrows.pop(i_s)
                fused_inline = True
                break

    # (ii) Segmented outer arcs meeting at floating joints (far from any text token)
    fused_arc = True
    while fused_arc:
        fused_arc = False
        best_pair: tuple[int, int, str, float] | None = None
        for ia in range(len(all_arrows)):
            a = all_arrows[ia]
            if a.is_equals and not a.is_single_shaft:
                continue
            for ib in range(ia + 1, len(all_arrows)):
                b = all_arrows[ib]
                if b.is_equals and not b.is_single_shaft:
                    continue
                # Never fuse a solid arrow with a dashed arrow (e.g. p252_i01 vertical `g_{i+1}^-` + dashed `h`)
                if a.dashed != b.dashed:
                    continue
                # Never fuse two complete headed arrows (e.g. consecutive globular arrows B->C and C->D in p057_i03)
                if a.has_true_head and b.has_true_head:
                    continue
                for mode, p_a, p_b in (
                    ("ht", a.head, b.tail),
                    ("th", a.tail, b.head),
                    ("tt", a.tail, b.tail),
                    ("hh", a.head, b.head),
                ):
                    # A genuine arrowhead is an arrow terminus, never an internal broken-arc joint
                    if (mode[0] == "h" and a.has_true_head) or (mode[1] == "h" and b.has_true_head):
                        continue
                    d = _dist(p_a, p_b)
                    if d <= 28.0 and _min_tok_dist(p_a) >= 10.0 and _min_tok_dist(p_b) >= 10.0:
                        # Avoid merging perpendicular/reversing segments (e.g. two sides of a square meeting
                        # near a corner node): require smooth continuation (turn angle < 65 deg)!
                        oa = a.tail if mode[0] == "h" else a.head
                        ob = b.head if mode[1] == "t" else b.tail
                        la = max(1.0, _dist(oa, p_a))
                        lb = max(1.0, _dist(p_b, ob))
                        cos_turn = ((p_a[0] - oa[0]) * (ob[0] - p_b[0]) + (p_a[1] - oa[1]) * (ob[1] - p_b[1])) / (la * lb)
                        if cos_turn >= 0.42 and _dist(oa, ob) > max(la, lb) + 4.0:
                            if best_pair is None or d < best_pair[3]:
                                best_pair = (ia, ib, mode, d)
        if best_pair is not None:
            ia, ib, mode, _d = best_pair
            a, b = all_arrows[ia], all_arrows[ib]
            pts_a = list(a.path_pts) if a.path_pts else [a.tail, a.head]
            pts_b = list(b.path_pts) if b.path_pts else [b.tail, b.head]
            if mode == "ht":
                merged_pts = pts_a + pts_b
                start_has_head = False
                end_has_head = b.has_true_head
            elif mode == "th":
                merged_pts = pts_b + pts_a
                start_has_head = False
                end_has_head = a.has_true_head
            elif mode == "tt":
                merged_pts = list(reversed(pts_a)) + pts_b
                start_has_head = a.has_true_head
                end_has_head = b.has_true_head
            else:  # "hh"
                merged_pts = pts_a + list(reversed(pts_b))
                start_has_head = False
                end_has_head = False
            # Orient so the genuine arrowhead (`has_true_head`) sits at `head`, breaking ties left-to-right!
            if start_has_head and not end_has_head:
                merged_pts = list(reversed(merged_pts))
                merged_has_head = True
            elif end_has_head and not start_has_head:
                merged_has_head = True
            else:
                if merged_pts[0][0] > merged_pts[-1][0]:
                    merged_pts = list(reversed(merged_pts))
                merged_has_head = start_has_head or end_has_head
            # If solid piece is in the chain, treat the merged outer arc as solid (only dashed if all dashed)
            is_dash = a.dashed and b.dashed
            is_eq = a.is_equals and b.is_equals and not merged_has_head
            merged_arrow = _RArrow(
                tail=merged_pts[0],
                head=merged_pts[-1],
                dashed=is_dash,
                bend=_recompute_bend(merged_pts),
                is_equals=is_eq,
                is_single_shaft=is_eq,
                has_true_head=merged_has_head,
                pts_bbox=a.pts_bbox.union(b.pts_bbox),
                path_pts=merged_pts,
            )
            all_arrows[ia] = merged_arrow
            all_arrows.pop(ib)
            fused_arc = True

    # Step 5: Cluster arrows into 1 or more side-by-side diagrams (via spatial proximity + shared node tokens)
    n_arr = len(all_arrows)
    adj_a: list[set[int]] = [set() for _ in range(n_arr)]
    for i in range(n_arr):
        bi = all_arrows[i].bbox.expanded(22.0, 22.0)
        for j in range(i + 1, n_arr):
            if bi.intersects(all_arrows[j].bbox):
                adj_a[i].add(j)
                adj_a[j].add(i)

    tok_to_arrs: dict[int, list[int]] = {}
    for ai, a in enumerate(all_arrows):
        for ep in (a.tail, a.head):
            best_ti = min(range(len(token_boxes)), key=lambda ti: _point_to_box_dist(ep, token_boxes[ti]))
            if _point_to_box_dist(ep, token_boxes[best_ti]) <= 30.0:
                tok_to_arrs.setdefault(best_ti, []).append(ai)
    for alist in tok_to_arrs.values():
        for i in range(len(alist)):
            for j in range(i + 1, len(alist)):
                adj_a[alist[i]].add(alist[j])
                adj_a[alist[j]].add(alist[i])

    a_vis = [False] * n_arr
    clusters: list[list[_RArrow]] = []
    for i in range(n_arr):
        if a_vis[i]:
            continue
        cl: list[_RArrow] = []
        st = [i]
        a_vis[i] = True
        while st:
            cur = st.pop()
            cl.append(all_arrows[cur])
            for nb in adj_a[cur]:
                if not a_vis[nb]:
                    a_vis[nb] = True
                    st.append(nb)
        clusters.append(cl)
    # Sort diagram panels in 2D reading order: group panels that overlap vertically (side-by-side panels
    # like premise => conclusion) into the same row, then sort rows top-to-bottom and panels left-to-right!
    def _cl_bbox(c: list[_RArrow]) -> BBox:
        return BBox(
            min(a.bbox.x0 for a in c),
            min(a.bbox.y0 for a in c),
            max(a.bbox.x1 for a in c),
            max(a.bbox.y1 for a in c),
        )

    panel_rows: list[list[tuple[BBox, list[_RArrow]]]] = []
    for cl in sorted(clusters, key=lambda c: min(a.bbox.y0 for a in c)):
        cbb = _cl_bbox(cl)
        placed = False
        for row in panel_rows:
            r_y0 = min(b.y0 for b, _ in row)
            r_y1 = max(b.y1 for b, _ in row)
            ov = min(r_y1, cbb.y1) - max(r_y0, cbb.y0)
            min_h = max(1.0, min(r_y1 - r_y0, cbb.height))
            if ov >= 0.25 * min_h or abs(((r_y0 + r_y1) * 0.5) - cbb.cy) <= 45.0:
                row.append((cbb, cl))
                placed = True
                break
        if not placed:
            panel_rows.append([(cbb, cl)])
    clusters = [
        cl
        for row in sorted(panel_rows, key=lambda r: min(b.y0 for b, _ in r))
        for _b, cl in sorted(row, key=lambda item: item[0].x0)
    ]

    # Assign each token group to its closest arrow cluster
    cl_toks: list[list[int]] = [[] for _ in clusters]
    for ti, tbb in enumerate(token_boxes):
        best_ci = min(
            range(len(clusters)),
            key=lambda ci: min(
                min(
                    _point_to_segment_dist((tbb.cx, tbb.cy), a.tail, a.head),
                    _point_to_box_dist(a.tail, tbb),
                    _point_to_box_dist(a.head, tbb),
                )
                for a in clusters[ci]
            ),
        )
        cl_toks[best_ci].append(ti)

    # Step 6: Build tikz-cd for each cluster
    tikzcd_blocks: list[str] = []
    total_nodes = 0
    total_edges = 0

    for cl, t_idxs in zip(clusters, cl_toks):
        if not t_idxs:
            continue
        endpoint_owners: set[int] = set()
        for a in cl:
            for ep in (a.tail, a.head):
                best_ti = min(t_idxs, key=lambda ti: _point_to_box_dist(ep, token_boxes[ti]))
                if _point_to_box_dist(ep, token_boxes[best_ti]) <= 24.0:
                    endpoint_owners.add(best_ti)

        node_idxs = [ti for ti in t_idxs if ti in endpoint_owners]
        label_idxs = [ti for ti in t_idxs if ti not in endpoint_owners]
        if len(node_idxs) < 2:
            return RasterDiagramResult(
                image.image_id, image.page, False, reason="fewer_than_2_nodes_resolved"
            )

        row_centers = _cluster_1d([token_boxes[ti].cy for ti in node_idxs], tol=22.0)
        col_centers = _cluster_1d([token_boxes[ti].cx for ti in node_idxs], tol=28.0)

        nodes: list[tuple[int, int, BBox, str]] = []  # (row, col, bb, latex)
        used_cells: set[tuple[int, int]] = set()
        for ti in node_idxs:
            bb = token_boxes[ti]
            r = _nearest_idx(bb.cy, row_centers)
            c = _nearest_idx(bb.cx, col_centers)
            while (r, c) in used_cells:
                c += 1
            used_cells.add((r, c))
            nodes.append((r, c, bb, _format_token_latex(token_groups[ti])))

        # Build edges
        edges: list[dict] = []
        for a in cl:
            src_i = min(range(len(nodes)), key=lambda ni: _point_to_box_dist(a.tail, nodes[ni][2]))
            dst_i = min(range(len(nodes)), key=lambda ni: _point_to_box_dist(a.head, nodes[ni][2]))
            if src_i == dst_i:
                continue
            edges.append(
                {
                    "src": src_i,
                    "dst": dst_i,
                    "arrow": a,
                    "label": "",
                    "swap": False,
                    "shift": "",
                }
            )

        if not edges:
            return RasterDiagramResult(image.image_id, image.page, False, reason="no_edges_resolved")

        # Handle parallel arrows between same unordered node pair
        pair_counts: dict[tuple[int, int], list[int]] = {}
        for ei, e in enumerate(edges):
            key = (min(e["src"], e["dst"]), max(e["src"], e["dst"]))
            pair_counts.setdefault(key, []).append(ei)
        for e_idxs in pair_counts.values():
            if len(e_idxs) == 2:
                e0, e1 = edges[e_idxs[0]], edges[e_idxs[1]]
                if not e0["arrow"].bend and not e1["arrow"].bend:
                    e0["shift"] = "shift left=0.8ex"
                    e1["shift"] = "shift right=0.8ex"

        # Separate panel captions (`in C`, `(Diag. Eval)`, `Objects (...)`, `Morphisms ...`) from edge labels,
        # and assign real edge labels to the nearest arrow polyline (`_point_to_arrow_dist`).
        import re as _re

        _CAPTION_TOKEN_RE = _re.compile(
            r"(?:\\text\{ in \}|Mo_\{rp\}|Morphisms|\bObjects\b|\\mathrm\{Obj\}ects|Dag\\mathrm\{Eval\}|\(d_\{ag\}|Yoneda)"
        )
        cl_y0 = min(a.bbox.y0 for a in cl)
        cl_y1 = max(a.bbox.y1 for a in cl)
        cl_cy = (cl_y0 + cl_y1) * 0.5
        top_captions: list[tuple[float, str]] = []
        bot_captions: list[tuple[float, str]] = []

        def _clean_caption(raw_c: str) -> str:
            c = raw_c.replace("Mo_{rp}hisms", r"\text{Morphisms }").replace(r"\mathrm{Obj}ects", r"\text{Objects }")
            c = c.replace(r"Dag\mathrm{Eval}", r"\text{Diag. Eval}").replace(r"(d_{ag}ram)", r"(\text{diagram})").replace(r"(d_{ag}", r"(\text{diag. }")
            c = c.replace("Yoneda", r"\text{Yoneda}")
            return c.strip()

        for ti in label_idxs:
            bb = token_boxes[ti]
            lbl = _format_token_latex(token_groups[ti])
            is_outside_y = bb.y0 >= cl_y1 + 5.0 or bb.y1 <= cl_y0 - 6.0
            if _CAPTION_TOKEN_RE.search(lbl) or (is_outside_y and r"\text{ in }" in lbl):
                clean_c = _clean_caption(lbl)
                if bb.cy < cl_cy:
                    top_captions.append((bb.x0, clean_c))
                else:
                    bot_captions.append((bb.x0, clean_c))
                continue
            best_e = min(
                edges,
                key=lambda e: _point_to_arrow_dist((bb.cx, bb.cy), e["arrow"]),
            )
            best_e["label"] = (best_e["label"] + " " + lbl).strip() if best_e["label"] else lbl
            best_e["label_count"] = best_e.get("label_count", 0) + 1
            a = best_e["arrow"]
            vx, vy = a.head[0] - a.tail[0], a.head[1] - a.tail[1]
            wx, wy = bb.cx - a.tail[0], bb.cy - a.tail[1]
            best_e["swap"] = (vx * wy - vy * wx) > 0

        # Structural quality gate: reject provably corrupted raster-to-tikzcd graphs so they fall back
        # cleanly to exact vector-traced local PDF instead of emitting mathematically broken diagrams!
        _CAPTION_BLEED_RE = _re.compile(r"(?:Mo_\{rp\}|Morphisms|Objects|Dag\\mathrm\{Eval\}|Yoneda|\\text\{ in \})")
        _SHREDDED_START_RE = _re.compile(r"^(?:\\times|\\to|\\circ|\\leftarrow|\)|\]|,)")
        for _r, _c, _bb, ntex in nodes:
            if "---" in ntex or _CAPTION_BLEED_RE.search(ntex) or _SHREDDED_START_RE.match(ntex.strip()):
                return RasterDiagramResult(image.image_id, image.page, False, reason=f"corrupted_node:{ntex[:24]}")
            if ntex.count("(") != ntex.count(")") or ntex.count("[") != ntex.count("]"):
                return RasterDiagramResult(image.image_id, image.page, False, reason=f"unbalanced_node:{ntex[:24]}")
        for e in edges:
            elbl = e["label"]
            if "---" in elbl or _CAPTION_BLEED_RE.search(elbl):
                return RasterDiagramResult(image.image_id, image.page, False, reason=f"corrupted_edge_label:{elbl[:24]}")
            if e.get("label_count", 0) >= 3:
                return RasterDiagramResult(image.image_id, image.page, False, reason="merged_edge_labels>=3")
            if e["arrow"].is_equals:
                s_tex = nodes[e["src"]][3]
                d_tex = nodes[e["dst"]][3]
                if r"\langle" in s_tex or r"\langle" in d_tex or r"\to" in s_tex or r"\to" in d_tex:
                    return RasterDiagramResult(image.image_id, image.page, False, reason="spurious_equal_node")
        if len(edges) >= 8:
            unlabeled = sum(1 for e in edges if not e["label"] and not e["arrow"].is_equals and not e["arrow"].dashed)
            labeled = sum(1 for e in edges if e["label"])
            if (unlabeled >= 4 and labeled < unlabeled) or (len(nodes) >= 16 and unlabeled >= 6):
                return RasterDiagramResult(image.image_id, image.page, False, reason="dense_graph_missing_labels")

        # Align nodes connected by a strictly vertical arrow into the same grid column when wide
        # node labels shifted their bounding-box centers apart (e.g. `p289_i01` vertical `h x id`).
        occupied = {(n[0], n[1]) for n in nodes}
        for e in edges:
            a = e["arrow"]
            if abs(a.tail[0] - a.head[0]) <= 5.0 and abs(a.tail[1] - a.head[1]) >= 20.0:
                si, di = e["src"], e["dst"]
                sr, sc, sbb, stex = nodes[si]
                dr, dc, dbb, dtex = nodes[di]
                if sr != dr and sc != dc:
                    target_c = min(sc, dc)
                    if sc != target_c and (sr, target_c) not in occupied:
                        occupied.discard((sr, sc))
                        occupied.add((sr, target_c))
                        nodes[si] = (sr, target_c, sbb, stex)
                    elif dc != target_c and (dr, target_c) not in occupied:
                        occupied.discard((dr, dc))
                        occupied.add((dr, target_c))
                        nodes[di] = (dr, target_c, dbb, dtex)
        used_cols = sorted({n[1] for n in nodes})
        if used_cols != list(range(len(used_cols))):
            col_remap = {c: idx for idx, c in enumerate(used_cols)}
            nodes = [(r, col_remap[c], bb, tex) for r, c, bb, tex in nodes]

        # Serialize cluster to tikz-cd
        # First detect canonical globular 2-cell natural-transformation patterns:
        # two parallel horizontal unlabeled edges `(r, c_src) => (r, c_src + 2)` crossed vertically by
        # a single isolated edge `(r - 1, c_src + 1) --(label)--> (r + 1, c_src + 1)` (e.g. whiskering /
        # horizontal composition of natural transformations F => G). Emit standard Mac Lane / Riehl
        # curved functor arrows + `Rightarrow` 2-cell!
        max_r = max(n[0] for n in nodes)
        max_c = max(n[1] for n in nodes)
        grid = {(n[0], n[1]): ni for ni, n in enumerate(nodes)}
        in_deg: dict[int, int] = {ni: 0 for ni in range(len(nodes))}
        out_deg: dict[int, int] = {ni: 0 for ni in range(len(nodes))}
        for e in edges:
            out_deg[e["src"]] += 1
            in_deg[e["dst"]] += 1

        globular_cells: dict[tuple[int, int], tuple[str, str, str, int, int, int]] = {}
        consumed_2cell_nodes: set[int] = set()
        consumed_2cell_edges: set[int] = set()
        # Group parallel unlabeled horizontal edges (dr == 0, dc == 2)
        pair_edges: dict[tuple[int, int], list[int]] = {}
        for ei, e in enumerate(edges):
            sr, sc = nodes[e["src"]][0], nodes[e["src"]][1]
            dr = nodes[e["dst"]][0] - sr
            dc = nodes[e["dst"]][1] - sc
            if dr == 0 and dc == 2 and not e["label"] and e["shift"]:
                pair_edges.setdefault((e["src"], e["dst"]), []).append(ei)

        for (src_ni, dst_ni), eidxs in pair_edges.items():
            if len(eidxs) != 2:
                continue
            r_mid, c_src = nodes[src_ni][0], nodes[src_ni][1]
            c_mid = c_src + 1
            top_ni = grid.get((r_mid - 1, c_mid))
            bot_ni = grid.get((r_mid + 1, c_mid))
            if top_ni is None or bot_ni is None:
                continue
            if in_deg[top_ni] != 0 or out_deg[top_ni] != 1 or in_deg[bot_ni] != 1 or out_deg[bot_ni] != 0:
                continue
            # Find the single vertical edge top_ni -> bot_ni
            v_ei = next((ei for ei, e in enumerate(edges) if e["src"] == top_ni and e["dst"] == bot_ni), None)
            if v_ei is None:
                continue
            globular_cells[(src_ni, dst_ni)] = (
                nodes[top_ni][3],
                nodes[bot_ni][3],
                edges[v_ei]["label"],
                top_ni,
                bot_ni,
                v_ei,
            )
            consumed_2cell_nodes.update((top_ni, bot_ni))
            consumed_2cell_edges.add(v_ei)
            consumed_2cell_edges.update(eidxs)

        if globular_cells:
            # Keep only active rows and columns (dropping top/bot label rows & empty midpoint columns)
            active_nodes = [ni for ni in range(len(nodes)) if ni not in consumed_2cell_nodes]
            active_rows = sorted({nodes[ni][0] for ni in active_nodes})
            active_cols = sorted({nodes[ni][1] for ni in active_nodes})
            r_map = {r: idx for idx, r in enumerate(active_rows)}
            c_map = {c: idx for idx, c in enumerate(active_cols)}
            new_grid = {(r_map[nodes[ni][0]], c_map[nodes[ni][1]]): ni for ni in active_nodes}
            outgoing_rem: dict[int, list[dict]] = {}
            for ei, e in enumerate(edges):
                if ei not in consumed_2cell_edges:
                    outgoing_rem.setdefault(e["src"], []).append(e)
            glob_by_src: dict[int, list[tuple[int, str, str, str]]] = {}
            for (s_ni, d_ni), (top_lbl, bot_lbl, cell_lbl, _, _, _) in sorted(
                globular_cells.items(), key=lambda kv: nodes[kv[0][0]][1]
            ):
                glob_by_src.setdefault(s_ni, []).append((d_ni, top_lbl, bot_lbl, cell_lbl))

            two_cell_arrows: list[str] = []
            cell_counter = 0
            row_lines: list[str] = []
            for r in range(len(active_rows)):
                cells: list[str] = []
                for c in range(len(active_cols)):
                    ni = new_grid.get((r, c))
                    if ni is None:
                        cells.append("")
                        continue
                    node_tex = nodes[ni][3]
                    if node_tex.startswith("["):
                        node_tex = "{" + node_tex + "}"
                    parts = [node_tex]
                    for e in outgoing_rem.get(ni, []):
                        dr = r_map[nodes[e["dst"]][0]] - r
                        dc = c_map[nodes[e["dst"]][1]] - c
                        dir_s = ("d" * dr if dr > 0 else "u" * (-dr)) + ("r" * dc if dc > 0 else "l" * (-dc))
                        if not dir_s:
                            continue
                        opts = [dir_s]
                        if e["label"]:
                            swap = "'" if e["swap"] else ""
                            opts.append(f'"{{{e["label"]}}}"{swap}')
                        parts.append("\\arrow[" + ", ".join(opts) + "]")
                    for d_ni, top_lbl, bot_lbl, cell_lbl in glob_by_src.get(ni, []):
                        cell_counter += 1
                        dc = c_map[nodes[d_ni][1]] - c
                        dir_s = "r" * dc if dc > 0 else "l" * (-dc)
                        u_name = f"U{cell_counter}"
                        d_name = f"D{cell_counter}"
                        parts.append(f'\\arrow[{dir_s}, bend left=42, "{{{top_lbl}}}", ""{{name={u_name}, below}}]')
                        parts.append(f'\\arrow[{dir_s}, bend right=42, "{{{bot_lbl}}}"\', ""{{name={d_name}, above}}]')
                        lbl_opt = f', "{{{cell_lbl}}}"' if cell_lbl else ""
                        two_cell_arrows.append(
                            f"  \\arrow[Rightarrow, from={u_name}, to={d_name}, shorten <=2pt, shorten >=2pt{lbl_opt}]"
                        )
                    cells.append(" ".join(parts))
                row_lines.append("  " + " & ".join(cells))
            body_cd = " \\\\\n".join(row_lines)
            if two_cell_arrows:
                body_cd += "\n" + "\n".join(two_cell_arrows)
            tikzcd_blocks.append(f"\\begin{{tikzcd}}[column sep=large]\n{body_cd}\n\\end{{tikzcd}}")
            total_nodes += len(active_nodes)
            total_edges += len(edges)
            continue

        outgoing: dict[int, list[dict]] = {}
        for e in edges:
            outgoing.setdefault(e["src"], []).append(e)

        row_lines: list[str] = []
        for r in range(max_r + 1):
            cells: list[str] = []
            for c in range(max_c + 1):
                ni = grid.get((r, c))
                if ni is None:
                    cells.append("")
                    continue
                node_tex = nodes[ni][3]
                if node_tex.startswith("["):
                    node_tex = "{" + node_tex + "}"
                parts = [node_tex]
                for e in outgoing.get(ni, []):
                    dst = nodes[e["dst"]]
                    dr = dst[0] - nodes[ni][0]
                    dc = dst[1] - nodes[ni][1]
                    dir_s = ("d" * dr if dr > 0 else "u" * (-dr)) + ("r" * dc if dc > 0 else "l" * (-dc))
                    if not dir_s:
                        continue
                    opts = [dir_s]
                    a: _RArrow = e["arrow"]
                    if a.is_equals and not e["label"]:
                        if nodes[e["src"]][3] == r"\cdots" or nodes[e["dst"]][3] == r"\cdots":
                            opts.append("no head")
                        else:
                            opts.append("equal")
                    elif a.dashed:
                        opts.append("dashed")
                    if a.bend:
                        opts.append(a.bend)
                    if e["shift"]:
                        opts.append(e["shift"])
                    if e["label"]:
                        swap = "'" if e["swap"] else ""
                        opts.append(f'"{{{e["label"]}}}"{swap}')
                    parts.append("\\arrow[" + ", ".join(opts) + "]")
                cells.append(" ".join(parts))
            row_lines.append("  " + " & ".join(cells))

        has_wide_horiz_label = any(
            nodes[e["dst"]][0] == nodes[e["src"]][0]
            and nodes[e["dst"]][1] != nodes[e["src"]][1]
            and len(e["label"]) >= 12
            for e in edges
        )
        has_dense_diagonals = (
            sum(
                1
                for e in edges
                if nodes[e["dst"]][0] != nodes[e["src"]][0] and nodes[e["dst"]][1] != nodes[e["src"]][1]
            )
            >= 3
            and len(nodes) <= 6
        )
        if has_dense_diagonals:
            cd_opt = "[row sep=huge, column sep=huge]"
        elif has_wide_horiz_label:
            cd_opt = "[column sep=huge]"
        else:
            cd_opt = ""
        cd_tex = f"\\begin{{tikzcd}}{cd_opt}\n" + " \\\\\n".join(row_lines) + "\n\\end{tikzcd}"
        if top_captions or bot_captions:
            arr_rows: list[str] = []
            if top_captions:
                top_s = " ".join(c for _, c in sorted(top_captions))
                arr_rows.append(top_s)
            arr_rows.append(cd_tex)
            if bot_captions:
                bot_s = " ".join(c for _, c in sorted(bot_captions))
                arr_rows.append(bot_s)
            cd_tex = "\\begin{array}{c}\n" + " \\\\[4pt]\n".join(arr_rows) + "\n\\end{array}"
        tikzcd_blocks.append(cd_tex)
        total_nodes += len(nodes)
        total_edges += len(edges)

    if not tikzcd_blocks:
        return RasterDiagramResult(image.image_id, image.page, False, reason="no_tikzcd_produced")

    return RasterDiagramResult(
        image_id=image.image_id,
        page=image.page,
        success=True,
        tikzcd_blocks=tikzcd_blocks,
        diagram_count=len(tikzcd_blocks),
        node_count=total_nodes,
        edge_count=total_edges,
    )
