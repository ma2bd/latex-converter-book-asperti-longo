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
