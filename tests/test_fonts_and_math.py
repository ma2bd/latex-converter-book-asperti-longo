"""Unit tests for deterministic font mapping, mathematical AST, and serialization."""

from __future__ import annotations

from pdf2latex.fonts import MappedKind, escape_latex_text, map_glyph
from pdf2latex.mathematics import (
    IdentifierNode,
    InferenceRuleNode,
    OverbraceNode,
    ScriptNode,
    SequenceNode,
    SymbolNode,
    UnderlineNode,
    serialize_math_node,
)
from pdf2latex.model import BBox, Glyph


def _make_glyph(char: str, font: str = "Times-Roman", size: float = 12.0) -> Glyph:
    return Glyph(
        glyph_id="p001_g00001",
        page=1,
        char=char,
        codepoint=ord(char),
        font=font,
        size=size,
        flags=0,
        bbox=BBox(10.0, 100.0, 16.0, 112.0),
        origin_x=10.0,
        baseline_y=110.0,
        color=0,
        render_order=1,
    )


def test_symbol_distinct_greek_and_operators() -> None:
    # Preserve varphi vs phi distinction
    assert map_glyph(_make_glyph("\u03c6", "Symbol")).latex == r"\varphi"
    assert map_glyph(_make_glyph("\u03d5", "Symbol")).latex == r"\phi"
    # Micro sign and Ohm sign in Symbol font
    assert map_glyph(_make_glyph("\u00b5", "Symbol")).latex == r"\mu"
    assert map_glyph(_make_glyph("\u2126", "Symbol")).latex == r"\Omega"
    assert map_glyph(_make_glyph("\u2206", "Symbol")).latex == r"\Delta"
    # Arrows and relations
    assert map_glyph(_make_glyph("\u2192", "Symbol")).latex == r"\to"
    assert map_glyph(_make_glyph("\u21d2", "Symbol")).latex == r"\Rightarrow"
    assert map_glyph(_make_glyph("\u2208", "Symbol")).latex == r"\in"
    assert map_glyph(_make_glyph("\u2297", "Symbol")).latex == r"\otimes"
    # Apple PUA floor/ceiling delimiters
    assert map_glyph(_make_glyph("\uf8ee", "Symbol")).latex == r"\lceil"
    assert map_glyph(_make_glyph("\uf8f0", "Symbol")).latex == r"\lfloor"
    assert map_glyph(_make_glyph("\uf8f9", "Symbol")).latex == r"\rceil"
    assert map_glyph(_make_glyph("\uf8fb", "Symbol")).latex == r"\rfloor"
    # Stray 0x1F control character excluded explicitly
    m_ctrl = map_glyph(_make_glyph("\x1f", "Symbol"))
    assert m_ctrl.kind == MappedKind.EXCLUDED_CONTROL
    assert m_ctrl.reason == "source_control_char_0x1f"


def test_macroman_ring_as_composition() -> None:
    m_rom = map_glyph(_make_glyph("\u02da", "Times-Roman"))
    assert m_rom.kind == MappedKind.COMPOSITION
    assert m_rom.latex == r"\circ"


def test_escape_latex_text() -> None:
    assert escape_latex_text("Gödel & Poincaré_1 #2 100%") == r'G\"{o}del \& Poincar\'{e}\_1 \#2 100\%'
    assert escape_latex_text("“quoted” — dash") == "``quoted'' --- dash"


def test_math_ast_serialization() -> None:
    # Nested script avoids TeX double-script error
    base = ScriptNode(base=IdentifierNode("T"), sup=IdentifierNode("2"))
    nested = ScriptNode(base=base, sup=IdentifierNode("op"))
    assert serialize_math_node(nested) == "{T^{2}}^{op}"

    # Underline + overbrace + inference rule
    ul = UnderlineNode(IdentifierNode("DOM", style="rm"))
    assert serialize_math_node(ul) == r"\underline{\mathrm{DOM}}"

    ob = OverbraceNode(
        body=SequenceNode([IdentifierNode("S"), SymbolNode(r"\oplus"), IdentifierNode("S")]),
        label=IdentifierNode("n"),
    )
    assert serialize_math_node(ob) == r"\overbrace{S\oplus S}^{n}"

    rule = InferenceRuleNode(
        premises=[SequenceNode([SymbolNode(r"\Gamma"), SymbolNode(r"\vdash"), IdentifierNode("A")])],
        conclusion=SequenceNode([SymbolNode(r"\Gamma"), SymbolNode(r"\vdash"), IdentifierNode("B")]),
        name=r"(\to I)",
    )
    assert serialize_math_node(rule) == r"\inferrule[(\to I)]{\Gamma\vdash A}{\Gamma\vdash B}"


def test_idiomatic_transformations() -> None:
    from pdf2latex.emit.idiomatic import idiomatic_transform_lines, to_title_case

    assert to_title_case("FUNCTORS AND NATURAL TRANSFORMATIONS") == "Functors and Natural Transformations"
    assert to_title_case("FIXPOINT OPERATORS AND CCCs") == "Fixpoint Operators and CCCs"
    assert to_title_case(r"\textbf{PART 2}: $\lambda$-CALCULUS") == r"\textbf{Part 2}: $\lambda$-Calculus"

    lines = [
        r"\begin{definition}",
        r"A \textbf{pullback} in $\mathbf{C}$ has $\mathrm{id}_{a}$, $\{\langle x,y\rangle /x\in A,y\in B\}$, $\{X/R\}$, $\{[N/x]M\}$, $g(-n)=\setminus g(n)$, $f:a\to b$ and $\delta\circ!\mathrm{fst}$, i.e. a morphism.",
        r"\end{definition}",
        r"\begin{tikzcd}",
        r"  a \arrow[r, \"{f\circ g}\"] & b",
        r"\end{tikzcd}",
        r"\begin{gather*}",
        r"f \circ g = h \\",
        r"g \circ k = m",
        r"\end{gather*}",
    ]
    out = "\n".join(idiomatic_transform_lines(lines))
    assert r"\defined{pullback}\index{pullback}" in out
    assert r"in~$\cat{C}$" in out
    assert r"\id_{a}" in out
    assert r"\{\langle x,y\rangle \mid x\in A,y\in B\}" in out
    assert r"\{X/R\}" in out
    assert r"\{[N/x]M\}" in out
    assert r"g(-n)=\bar{g}(n)" in out
    assert r"f \colon a\to b" in out
    assert r"\delta\circ\mathord{!}\fst" in out
    assert r"f\,\circ\, g" in out
    assert r"\ie{}" in out
    assert r"\begin{align*}" in out
    assert r"f \circ g &= h \\" in out


def test_bibtex_parsing_and_citation_linking() -> None:
    from pdf2latex.document.bibtex import (
        build_citation_index,
        link_in_text_citations,
        parse_bib_entry,
        serialize_bibtex,
    )

    rec1 = parse_bib_entry(
        "MacLane1971",
        r"Mac Lane S. [1971] \textbf{Categories for the Working Mathematician}. Springer-Verlag.",
        "Mac Lane S. [1971] Categories for the Working Mathematician. Springer-Verlag.",
        295,
    )
    rec2 = parse_bib_entry(
        "Barr1985",
        r'Barr M., Wells C.F. [1985] "Toposes and Theories", \textbf{Grundlehren}, Springer.',
        'Barr M., Wells C.F. [1985] "Toposes and Theories", Grundlehren, Springer.',
        290,
    )
    bib_text = serialize_bibtex([rec1, rec2])
    assert "@book{MacLane1971," in bib_text
    assert "author = {Mac Lane, S.}," in bib_text
    assert "author = {Barr, M. and Wells, C.F.}," in bib_text

    idx = build_citation_index([rec1, rec2])
    linked = link_in_text_citations(
        ["See Mac Lane (1971) and Barr and Wells (1985) for details."],
        idx,
    )
    assert linked == [r"See \citet{MacLane1971} and \citet{Barr1985} for details."]


def test_baseline_not_inverted_by_heavy_subscripts() -> None:
    from pdf2latex.geometry import ScriptRole, build_visual_lines
    from pdf2latex.profile import load_profile

    # Simulate `= id_{G(c)}` where subscript `G(c)` (4 glyphs at y=103) outnumbers main `=id` (3 glyphs at y=100)
    def g(ch: str, x: float, y: float, idx: int) -> Glyph:
        return Glyph(
            glyph_id=f"p001_g{idx:05d}",
            page=1,
            char=ch,
            codepoint=ord(ch),
            font="Times-Roman",
            size=12.0,
            flags=0,
            bbox=BBox(x, y - 10.0, x + 6.0, y + 2.0),
            origin_x=x,
            baseline_y=y,
            color=0,
            render_order=idx,
        )

    glyphs = [
        g("=", 100.0, 100.0, 1),
        g("i", 108.0, 100.0, 2),
        g("d", 114.0, 100.0, 3),
        g("G", 120.0, 103.0, 4),
        g("(", 126.0, 103.0, 5),
        g("c", 132.0, 103.0, 6),
        g(")", 138.0, 103.0, 7),
    ]
    lines = build_visual_lines(glyphs, page=1, profile=load_profile())
    assert len(lines) == 1
    assert lines[0].baseline_y == 100.0
    roles = [(it.glyph.char, it.role) for it in lines[0].items]
    assert roles[:3] == [("=", ScriptRole.MAIN), ("i", ScriptRole.MAIN), ("d", ScriptRole.MAIN)]
    assert all(r == ScriptRole.SUB for _, r in roles[3:])


def test_list_item_stops_before_outdented_paragraph() -> None:
    from pdf2latex.geometry import VisualLine, build_visual_lines
    from pdf2latex.layout.analyzer import _collect_paragraph_lines
    from pdf2latex.profile import load_profile

    def make_line(text: str, x0: float, y: float) -> VisualLine:
        gs = []
        cx = x0
        for idx, ch in enumerate(text):
            w = 5.0 if ch != " " else 3.0
            gs.append(
                Glyph(
                    glyph_id=f"p001_g{int(y)}_{idx}",
                    page=1,
                    char=ch,
                    codepoint=ord(ch),
                    font="Times-Italic",
                    size=12.0,
                    flags=2,
                    bbox=BBox(cx, y - 10.0, cx + w, y + 2.0),
                    origin_x=cx,
                    baseline_y=y,
                    color=0,
                    render_order=idx,
                )
            )
            cx += w
        return build_visual_lines(gs, page=1, profile=load_profile())[0]

    lines = [
        make_line("3. identities coincide with those of C.", x0=77.0, y=100.0),
        make_line("A subcategory is full if every hom-set matches.", x0=58.0, y=118.0),
    ]
    grp, next_i, _, _ = _collect_paragraph_lines(lines, 0, set(), load_profile(), stop_on_list=True)
    assert len(grp) == 1
    assert next_i == 1


def test_parenthetical_math_remark_not_glued_to_variable() -> None:
    from pdf2latex.geometry import build_visual_lines
    from pdf2latex.mathematics import parse_mixed_line, serialize_mixed_segments
    from pdf2latex.profile import load_profile

    text = "retract of b (a<b)"
    gs = []
    cx = 58.0
    for idx, ch in enumerate(text):
        w = 5.5 if ch != " " else 3.2
        gs.append(
            Glyph(
                glyph_id=f"p001_r{idx}",
                page=1,
                char=ch,
                codepoint=ord(ch),
                font="Times-Roman",
                size=12.0,
                flags=0,
                bbox=BBox(cx, 90.0, cx + w, 102.0),
                origin_x=cx,
                baseline_y=100.0,
                color=0,
                render_order=idx,
            )
        )
        cx += w
    profile = load_profile()
    ln = build_visual_lines(gs, page=1, profile=profile)[0]
    segs, _ = parse_mixed_line(ln, profile)
    out = serialize_mixed_segments(segs)
    assert "$b$ $(a<b)$" in out or "$b$ ($a<b$)" in out
    assert "$b(a<b)$" not in out

    # Also test parenthetical bold notation remark without a relation, e.g. `of b (Ret) is`
    gs2 = []
    cx = 58.0
    for idx, ch in enumerate("of b (C) is"):
        w = 5.5 if ch != " " else 3.2
        is_b = ch in ("b", "C")
        gs2.append(
            Glyph(
                glyph_id=f"p001_rb{idx}",
                page=1,
                char=ch,
                codepoint=ord(ch),
                font="Times-Bold" if is_b else "Times-Roman",
                size=12.0,
                flags=16 if is_b else 0,
                bbox=BBox(cx, 90.0, cx + w, 102.0),
                origin_x=cx,
                baseline_y=100.0,
                color=0,
                render_order=idx,
            )
        )
        cx += w
    ln2 = build_visual_lines(gs2, page=1, profile=profile)[0]
    segs2, _ = parse_mixed_line(ln2, profile)
    out2 = serialize_mixed_segments(segs2)
    assert r"\mathbf{b}(\mathbf{C})" not in out2


def test_short_continuation_and_justified_rhs_are_display_math() -> None:
    from pdf2latex.geometry import build_visual_lines
    from pdf2latex.layout.analyzer import _is_display_math_line
    from pdf2latex.profile import load_profile

    profile = load_profile()

    def make_ln(text: str, x0: float = 120.0) -> object:
        gs = []
        cx = x0
        for idx, ch in enumerate(text):
            w = 5.5 if ch != " " else 3.5
            gs.append(
                Glyph(
                    glyph_id=f"p001_eq{idx}",
                    page=1,
                    char=ch,
                    codepoint=ord(ch),
                    font="Times-Roman",
                    size=12.0,
                    flags=0,
                    bbox=BBox(cx, 90.0, cx + w, 102.0),
                    origin_x=cx,
                    baseline_y=100.0,
                    color=0,
                    render_order=idx,
                )
            )
            cx += w
        return build_visual_lines(gs, page=1, profile=profile)[0]

    assert _is_display_math_line(make_ln("= a")) is True
    assert _is_display_math_line(make_ln("= Kx")) is True
    assert _is_display_math_line(make_ln("= T(f)     since T is a functor")) is True


def test_unshifted_degree_symbol_becomes_lifting_superscript() -> None:
    from pdf2latex.geometry import build_visual_lines
    from pdf2latex.mathematics import parse_mixed_line, serialize_mixed_segments
    from pdf2latex.profile import load_profile

    profile = load_profile()
    # Unshifted Symbol U+00B0 attached to `a` -> `$a^{\circ}$` (lifting), while +3pt shifted `°` -> `\circ`
    gs = [
        Glyph("p1_1", 1, "a", ord("a"), "Times-Roman", 12.0, 0, BBox(58, 90, 64, 102), 58, 100.0, 0, 1),
        Glyph("p1_2", 1, "\u00b0", 0x00B0, "Symbol", 12.0, 0, BBox(64, 90, 69, 102), 64, 100.0, 0, 2),
    ]
    ln = build_visual_lines(gs, page=1, profile=profile)[0]
    segs, _ = parse_mixed_line(ln, profile)
    assert serialize_mixed_segments(segs) == r"$a^{\circ}$"
