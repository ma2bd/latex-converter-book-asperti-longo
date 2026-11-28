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
        r"A \textbf{pullback} in $\mathbf{C}$ has $\mathrm{id}_{a}$, $\{\langle x,y\rangle /x\in A,y\in B\}$, $\{X/R\}$, $\{[N/x]M\}$, $g(-n)=\setminus g(n)$, $f:a\to b$ and $\delta\circ!\mathrm{fst}$, i. e. a morphism, e. g. an arrow.",
        r"\end{definition}",
        r"\begin{remark*}",
        r"An \textbf{admissible family} is \textbf{not} a \textbf{pPO} category.",
        r"\end{remark*}",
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
    assert r"\defined{admissible family}\index{admissible family}" in out
    assert r"\textbf{not}" in out
    assert r"\textbf{pPO}" in out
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
    assert r"\eg{}" in out
    assert "i. e." not in out
    assert "e. g." not in out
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
    rec3 = parse_bib_entry(
        "Arbib1975",
        r"Arbib M., Manes E. [1975] \textbf{Arrows Structures and functors}. Academic Press.",
        "Arbib M., Manes E. [1975] Arrows Structures and functors. Academic Press.",
        290,
    )
    rec4 = parse_bib_entry(
        "Arbib1975a",
        r'Arbib M., Manes E. [1975a] "Adjoint Machines", \textbf{JPAA}.',
        'Arbib M., Manes E. [1975a] "Adjoint Machines", JPAA.',
        290,
    )
    rec5 = parse_bib_entry(
        "Lafont1988",
        r'Lafont Y. [1988] "Linear abstract machine", \textbf{TCS}.',
        'Lafont Y. [1988] "Linear abstract machine", TCS.',
        294,
    )
    rec6 = parse_bib_entry(
        "Lafont1988_2",
        r'Lafont Y. [1988] "Logiques", Ph.D. Thesis.',
        'Lafont Y. [1988] "Logiques", Ph.D. Thesis.',
        294,
    )
    bib_text = serialize_bibtex([rec1, rec2, rec3, rec4])
    assert "@book{MacLane1971," in bib_text
    assert "author = {Mac Lane, S.}," in bib_text
    assert "author = {Barr, M. and Wells, C.F.}," in bib_text

    idx = build_citation_index([rec1, rec2, rec3, rec4, rec5, rec6])
    linked = link_in_text_citations(
        [
            "See Mac Lane (1971), Barr and Wells (1985), Arbib and Manes (1975), "
            "Arbib and Manes (1975a), and Lafont (1988) for details."
        ],
        idx,
    )
    assert linked == [
        r"See \citet{MacLane1971}, \citet{Barr1985}, \citet{Arbib1975}, "
        r"\citet{Arbib1975a}, and Lafont (1988) for details."
    ]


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

    # Wrapped mid-sentence cross-references starting with `8.3.4 ` or `7.1.6. ` must NOT split a paragraph
    wrapped_ref = [
        make_line("every inference rule of the calculus in", x0=57.0, y=100.0),
        make_line("8.3.4 a respective semantic rule.", x0=57.0, y=118.0),
    ]
    grp_ref, next_ref, _, _ = _collect_paragraph_lines(wrapped_ref, 0, set(), load_profile())
    assert len(grp_ref) == 2
    assert next_ref == 2

    wrapped_ref_dot = [
        make_line("satisfies equation ii in definition", x0=57.0, y=100.0),
        make_line("7.1.6. For any f we have the result.", x0=57.0, y=118.0),
    ]
    grp_dot, next_dot, _, _ = _collect_paragraph_lines(wrapped_ref_dot, 0, set(), load_profile())
    assert len(grp_dot) == 2
    assert next_dot == 2

    # Genuine hierarchical outline sub-items after a completed sentence MUST still start a new paragraph
    outline_items = [
        make_line("We distinguish two cases.", x0=57.0, y=100.0),
        make_line("1.1. The left upper sequent is initial.", x0=57.0, y=118.0),
    ]
    grp_out, next_out, _, _ = _collect_paragraph_lines(outline_items, 0, set(), load_profile())
    assert len(grp_out) == 1
    assert next_out == 1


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

    # Also test parenthetical bold notation remark without a relation, e.g. `of b (Ret_b)` is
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

    # Math operators inside function calls (`g(min{x,y})`, `G(fst)`) must stay glued in one math span
    gs3 = []
    cx = 58.0
    for idx, ch in enumerate("set f(x,y) = g(min{x,y}) and G(fst)"):
        w = 5.5 if ch != " " else 3.2
        gs3.append(
            Glyph(f"p001_op{idx}", 1, ch, ord(ch), "Times-Roman", 12.0, 0, BBox(cx, 90.0, cx + w, 102.0), cx, 100.0, 0, idx)
        )
        cx += w
    ln3 = build_visual_lines(gs3, page=1, profile=profile)[0]
    segs3, _ = parse_mixed_line(ln3, profile)
    out3 = serialize_mixed_segments(segs3)
    assert r"$f(x,y)=g(\mathrm{min}\{x,y\})$" in out3
    assert r"$G(\mathrm{fst})$" in out3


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


def test_models_parity_and_nested_scripts_and_turnstiles() -> None:
    from pdf2latex.emit.idiomatic import idiomatic_transform_lines
    from pdf2latex.geometry import build_visual_lines
    from pdf2latex.mathematics import (
        parse_display_math_line,
        parse_mixed_line,
        serialize_math_node,
        serialize_mixed_segments,
    )
    from pdf2latex.profile import load_profile

    profile = load_profile()

    # 1. `|a| =` must NOT become `|a\models`, while `TS_A |= M = N` MUST become `\models`
    lines = [
        r"$|X\times Y|= \{a\}$ and $|!X| = \{a\}$ and $\mathbf{TS}_{\mathbf{A}} |= M = N$",
        r"\begin{definition}",
        r"\begin{tabular}{ll}",
        r"\textbf{BEFORE} & \textbf{AFTER} \\",
        r"\end{tabular}",
        r"\end{definition}",
    ]
    out = "\n".join(idiomatic_transform_lines(lines))
    assert r"|X\times Y| = \{a\}" in out
    assert r"|\mathord{!}X| = \{a\}" in out
    assert r"\mathbf{TS}_{\mathbf{A}} \models M = N" in out
    assert r"\defined{BEFORE}" not in out

    # 2. Nested script recovery: `[M]_{\Delta\cup\{x^\tau\}}` and `c_0^{c_0}`
    def mg(ch: str, x: float, y: float, idx: int, font: str = "Times-Roman") -> Glyph:
        return Glyph(f"p1_ns{idx}", 1, ch, ord(ch), font, 12.0, 0, BBox(x, y - 10, x + 5.5, y + 2), x, y, 0, idx)

    gs_nested = [
        mg("[", 100.0, 100.0, 1),
        mg("M", 106.0, 100.0, 2),
        mg("]", 114.0, 100.0, 3),
        mg("\u2206", 120.0, 103.0, 4, "Symbol"),
        mg("\u222a", 126.0, 103.0, 5, "Symbol"),
        mg("{", 132.0, 103.0, 6),
        mg("x", 138.0, 103.0, 7),
        mg("\u03c4", 144.0, 100.0, 8, "Symbol"),
        mg("}", 150.0, 103.0, 9),
    ]
    ln_nested = build_visual_lines(gs_nested, page=1, profile=profile)[0]
    tex_nested = serialize_math_node(parse_display_math_line(ln_nested, profile))
    assert tex_nested == r"[M]_{\Delta\cup\{x^{\tau}\}}"

    gs_c0 = [
        mg("c", 100.0, 100.0, 1),
        mg("0", 106.0, 103.0, 2),
        mg("c", 112.0, 97.0, 3),
        mg("0", 118.0, 100.0, 4),
    ]
    ln_c0 = build_visual_lines(gs_c0, page=1, profile=profile)[0]
    tex_c0 = serialize_math_node(parse_display_math_line(ln_c0, profile))
    assert tex_c0 == r"c_{0}^{c_{0}}"

    # 3. Reversed PUA turnstile `\uf8fa\uf8e7` and `|\uf8e7` and `|__` -> `\vdash`
    gs_ts = [
        mg("A", 100.0, 100.0, 1),
        mg("\uf8fa", 108.0, 100.0, 2, "Symbol"),
        mg("\uf8e7", 113.0, 100.0, 3, "Symbol"),
        mg("B", 122.0, 100.0, 4),
    ]
    ln_ts = build_visual_lines(gs_ts, page=1, profile=profile)[0]
    tex_ts = serialize_math_node(parse_display_math_line(ln_ts, profile))
    assert tex_ts == r"A\vdash B"

    # 4. Indefinite article `a` before `\lambda`-term and possessive `CCC's` stay prose
    gs_art = []
    cx = 58.0
    for idx, (ch, font) in enumerate(
        [(c, "Times-Roman") for c in "is a "]
        + [("\u03bb", "Symbol")]
        + [(c, "Times-Roman") for c in "-term in CCC's"]
    ):
        w = 5.5 if ch != " " else 3.2
        gs_art.append(Glyph(f"p1_a{idx}", 1, ch, ord(ch), font, 12.0, 0, BBox(cx, 90, cx + w, 102), cx, 100.0, 0, idx))
        cx += w
    ln_art = build_visual_lines(gs_art, page=1, profile=profile)[0]
    segs_art, _ = parse_mixed_line(ln_art, profile)
    out_art = serialize_mixed_segments(segs_art)
    assert r"is a $\lambda$-term in CCC's" in out_art


def test_errata_application_and_red_cover_note() -> None:
    from pdf2latex.document.assembler import AssembledBook
    from pdf2latex.emit.errata import apply_errata_to_chapter
    from pdf2latex.emit.latex_emitter import _build_titlepage_tex
    from pdf2latex.layout.analyzer import LayoutBlock

    # Page-scoped errata rule applies on exact source PDF page and wraps correction in \erratum{...}
    lines = [
        "% --- Source PDF page 135 ---",
        r"  \item[(i)] 0 $xZ\cong Z$",
        "% --- Source PDF page 136 ---",
        r"  \item[(i)] 0 $xZ\cong Z$",
    ]
    updated, applied, _unmatched = apply_errata_to_chapter(6, lines)
    assert "6.4" in applied
    assert r"\erratum{0}" in updated[1]
    # Second occurrence on another page is untouched (single-application rule)
    assert updated[3] == lines[3]

    # Red editorial cover note on titlepage reflects apply_errata flag
    tp_block = LayoutBlock(
        kind="title_line",
        page=1,
        y0=260.0,
        y1=290.0,
        bbox=BBox(50.0, 260.0, 400.0, 290.0),
        latex="Sample Title",
        raw_text="Sample Title",
        meta={"size": 24.0},
    )
    book_with = AssembledBook(title_lines=[tp_block], apply_errata=True)
    tp_with = _build_titlepage_tex(book_with)
    assert r"\fcolorbox{ErrataRed}{white}" in tp_with
    assert r"\normalsize\bfseries\color{ErrataRed}" in tp_with
    assert "IMPORTANT: This experimental" in tp_with
    assert "not meant to be distributed" in tp_with
    assert "Corrections to suspected errata are highlighted in red." in tp_with

    book_without = AssembledBook(title_lines=[tp_block], apply_errata=False)
    tp_without = _build_titlepage_tex(book_without)
    assert r"\color{ErrataRed}" in tp_without
    assert "IMPORTANT: This experimental" in tp_without
    assert "highlighted in red" not in tp_without


def test_display_math_leading_equation_tags() -> None:
    from pdf2latex.emit.idiomatic import idiomatic_transform_lines
    from pdf2latex.geometry import build_visual_lines
    from pdf2latex.mathematics import parse_display_math_line, serialize_math_node
    from pdf2latex.profile import load_profile

    profile = load_profile()

    def make_line(runs: list[tuple[str, str, float]]) -> object:
        gs = []
        idx = 1
        for text, font, x0 in runs:
            cx = x0
            for ch in text:
                w = 5.5 if ch != " " else 3.0
                gs.append(
                    Glyph(f"p1_t{idx}", 1, ch, ord(ch), font, 12.0, 0, BBox(cx, 90.0, cx + w, 102.0), cx, 100.0, 0, idx)
                )
                cx += w
                idx += 1
        return build_visual_lines(gs, page=1, profile=profile)[0]

    # 1. `β).   eval = f` -> `\mathrm{eval}=f \tag{$\beta$}` (all glyphs accounted for)
    ln_beta = make_line([("\u03b2)", "Symbol", 117.0), (".   ", "Times-Italic", 128.0), ("eval=f", "Times-Italic", 142.0)])
    tex_beta = serialize_math_node(parse_display_math_line(ln_beta, profile, allow_tag=True))
    assert tex_beta == r"\mathrm{eval}=f \tag{$\beta$}"
    assert all(it.glyph.disposition.value != "pending" for it in ln_beta.items)

    # 2. `(→β)   (λx:A.M)N = M` -> `\tag{$\to\beta$}` and idiomatic transform keeps `x:A` untouched
    ln_arr = make_line(
        [("(\u2192\u03b2)", "Symbol", 115.0), ("   ", "Times-Roman", 137.0), ("(", "Times-Roman", 150.0), ("\u03bb", "Symbol", 156.0), ("x:A.M)N=M", "Times-Roman", 162.0)]
    )
    tex_arr = serialize_math_node(parse_display_math_line(ln_arr, profile, allow_tag=True))
    assert tex_arr.endswith(r" \tag{$\to\beta$}")
    assert all(it.glyph.disposition.value != "pending" for it in ln_arr.items)
    idio = "\n".join(idiomatic_transform_lines([r"\[", tex_arr, r"\]"]))
    assert r"x:A.M" in idio
    assert r"\tag{$\to\beta$}" in idio

    # 3. `(axiom)   x=x` -> plain text `\tag{axiom}`
    ln_ax = make_line([("(axiom)", "Times-Roman", 100.0), ("     ", "Times-Roman", 140.0), ("x=x", "Times-Italic", 170.0)])
    tex_ax = serialize_math_node(parse_display_math_line(ln_ax, profile, allow_tag=True))
    assert tex_ax == r"x=x \tag{axiom}"
    assert all(it.glyph.disposition.value != "pending" for it in ln_ax.items)

    # 4. Dot-delimited tags (`β.  eval = f`, `c0.  x = y`) -> `\tag{$\beta$}`, `\tag{c0}`
    ln_bdot = make_line([("\u03b2", "Symbol", 205.0), (".  ", "Times-Roman", 211.0), ("eval=f", "Times-Italic", 224.0)])
    tex_bdot = serialize_math_node(parse_display_math_line(ln_bdot, profile, allow_tag=True))
    assert tex_bdot == r"\mathrm{eval}=f \tag{$\beta$}"
    assert all(it.glyph.disposition.value != "pending" for it in ln_bdot.items)

    ln_c0 = make_line([("c0.", "Times-Roman", 117.0), ("  ", "Times-Roman", 134.0), ("x=y", "Times-Italic", 142.0)])
    tex_c0 = serialize_math_node(parse_display_math_line(ln_c0, profile, allow_tag=True))
    assert tex_c0 == r"x=y \tag{c0}"
    assert all(it.glyph.disposition.value != "pending" for it in ln_c0.items)

    # 5. Tuple LHS `(h,k)   = (a,b)` must NOT be treated as a tag
    ln_tup = make_line([("(h,k)", "Times-Italic", 100.0), ("   ", "Times-Roman", 128.0), ("=(a,b)", "Times-Italic", 140.0)])
    tex_tup = serialize_math_node(parse_display_math_line(ln_tup, profile, allow_tag=True))
    assert r"\tag{" not in tex_tup
    assert tex_tup == "(h,k)=(a,b)"


def test_wide_inline_math_clause_gap_uses_enspace() -> None:
    from pdf2latex.geometry import build_visual_lines
    from pdf2latex.mathematics import parse_mixed_line, serialize_mixed_segments
    from pdf2latex.profile import load_profile

    profile = load_profile()
    # Simulate `in A×B  p(x)=x` with a wide (>=5.5pt) gap between `B` and `p`
    runs = [
        ("in ", "Times-Roman", 100.0),
        ("A", "Times-Italic", 114.0),
        ("\u00d7", "Symbol", 121.0),
        ("B", "Times-Italic", 128.0),
        ("  ", "Times-Roman", 134.0),
        ("p(x)=x", "Times-Italic", 141.0),
    ]
    gs = []
    idx = 1
    for text, font, x0 in runs:
        cx = x0
        for ch in text:
            w = 5.5 if ch != " " else 3.0
            gs.append(
                Glyph(f"p1_w{idx}", 1, ch, ord(ch), font, 12.0, 0, BBox(cx, 90.0, cx + w, 102.0), cx, 100.0, 0, idx)
            )
            cx += w
            idx += 1
    ln = build_visual_lines(gs, page=1, profile=profile)[0]
    segs, _ = parse_mixed_line(ln, profile)
    tex = serialize_mixed_segments(segs)
    assert r"A\times B\enspace p(x)=x" in tex
    assert all(it.glyph.disposition.value != "pending" for it in ln.items)
