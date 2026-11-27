"""Complete deterministic glyph mapping for all 11 fonts in Categories, Types, and Structures.

Verified against the complete character inventory of all 590,434 glyphs across 300 pages.
Preserves mathematical distinctions (e.g., \\varphi vs \\phi, Greek vs Latin, composition vs degree,
floor/ceiling PUA delimiters, turnstiles, QED markers) without lossy normalization.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from pdf2latex.model import Glyph


class MappedKind(str, Enum):
    TEXT = "text"
    MATH_SYMBOL = "math_symbol"
    MATH_OPERATOR = "math_operator"
    MATH_RELATION = "math_relation"
    MATH_DELIMITER = "math_delimiter"
    COMPOSITION = "composition"
    QED = "qed"
    PUA_TURNSTILE_LEFT = "pua_turnstile_left"
    PUA_TURNSTILE_RIGHT = "pua_turnstile_right"
    EXCLUDED_CONTROL = "excluded_control"
    WHITESPACE = "whitespace"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True)
class GlyphMapping:
    kind: MappedKind
    latex: str
    requires_math: bool = False
    is_greek_lookalike: bool = False
    reason: str = ""


# Complete mapping of all 104 distinct Unicode codepoints observed in Symbol fonts
# (/ACEPED+Symbol Type0+ToUnicode and /ACFKFF+Symbol TrueType+WinAnsiEncoding).
SYMBOL_LATEX_MAP: dict[int, GlyphMapping] = {
    # Stray Mac Word 5.1 control char rendered as missing-glyph box in Distiller PDF
    0x001F: GlyphMapping(MappedKind.EXCLUDED_CONTROL, "", reason="source_control_char_0x1f"),
    0x0020: GlyphMapping(MappedKind.WHITESPACE, " "),
    # ASCII punctuation / digits typed while Symbol font remained active
    0x0021: GlyphMapping(MappedKind.MATH_SYMBOL, "!", requires_math=True),
    0x0028: GlyphMapping(MappedKind.MATH_DELIMITER, "(", requires_math=True),
    0x0029: GlyphMapping(MappedKind.MATH_DELIMITER, ")", requires_math=True),
    0x002C: GlyphMapping(MappedKind.MATH_SYMBOL, ",", requires_math=True),
    0x002E: GlyphMapping(MappedKind.MATH_SYMBOL, ".", requires_math=True),
    0x002F: GlyphMapping(MappedKind.MATH_SYMBOL, "/", requires_math=True),
    0x0030: GlyphMapping(MappedKind.MATH_SYMBOL, "0", requires_math=True),
    0x0031: GlyphMapping(MappedKind.MATH_SYMBOL, "1", requires_math=True),
    0x0032: GlyphMapping(MappedKind.MATH_SYMBOL, "2", requires_math=True),
    0x0033: GlyphMapping(MappedKind.MATH_SYMBOL, "3", requires_math=True),
    0x003A: GlyphMapping(MappedKind.MATH_RELATION, ":", requires_math=True),
    0x003B: GlyphMapping(MappedKind.MATH_SYMBOL, ";", requires_math=True),
    0x003C: GlyphMapping(MappedKind.MATH_RELATION, "<", requires_math=True),
    0x003D: GlyphMapping(MappedKind.MATH_RELATION, "=", requires_math=True),
    0x003E: GlyphMapping(MappedKind.MATH_RELATION, ">", requires_math=True),
    0x003F: GlyphMapping(MappedKind.MATH_SYMBOL, "?", requires_math=True),
    0x005B: GlyphMapping(MappedKind.MATH_DELIMITER, "[", requires_math=True),
    0x005D: GlyphMapping(MappedKind.MATH_DELIMITER, "]", requires_math=True),
    0x005F: GlyphMapping(MappedKind.MATH_SYMBOL, r"\_", requires_math=True),
    0x007B: GlyphMapping(MappedKind.MATH_DELIMITER, r"\{", requires_math=True),
    0x007C: GlyphMapping(MappedKind.MATH_DELIMITER, r"\mid", requires_math=True),
    0x007D: GlyphMapping(MappedKind.MATH_DELIMITER, r"\}", requires_math=True),
    # WinAnsi Symbol math glyphs
    0x00B0: GlyphMapping(MappedKind.COMPOSITION, r"\circ", requires_math=True),
    0x00B5: GlyphMapping(MappedKind.MATH_SYMBOL, r"\mu", requires_math=True),
    0x00D7: GlyphMapping(MappedKind.MATH_OPERATOR, r"\times", requires_math=True),
    # Uppercase Greek (distinct commands vs Latin-identical capitals)
    0x0391: GlyphMapping(MappedKind.MATH_SYMBOL, "A", requires_math=True, is_greek_lookalike=True),
    0x0392: GlyphMapping(MappedKind.MATH_SYMBOL, "B", requires_math=True, is_greek_lookalike=True),
    0x0393: GlyphMapping(MappedKind.MATH_SYMBOL, r"\Gamma", requires_math=True),
    0x0395: GlyphMapping(MappedKind.MATH_SYMBOL, "E", requires_math=True, is_greek_lookalike=True),
    0x0397: GlyphMapping(MappedKind.MATH_SYMBOL, "H", requires_math=True, is_greek_lookalike=True),
    0x0398: GlyphMapping(MappedKind.MATH_SYMBOL, r"\Theta", requires_math=True),
    0x0399: GlyphMapping(MappedKind.MATH_SYMBOL, "I", requires_math=True, is_greek_lookalike=True),
    0x039A: GlyphMapping(MappedKind.MATH_SYMBOL, "K", requires_math=True, is_greek_lookalike=True),
    0x039B: GlyphMapping(MappedKind.MATH_SYMBOL, r"\Lambda", requires_math=True),
    0x039C: GlyphMapping(MappedKind.MATH_SYMBOL, "M", requires_math=True, is_greek_lookalike=True),
    0x039D: GlyphMapping(MappedKind.MATH_SYMBOL, "N", requires_math=True, is_greek_lookalike=True),
    0x039E: GlyphMapping(MappedKind.MATH_SYMBOL, r"\Xi", requires_math=True),
    0x03A0: GlyphMapping(MappedKind.MATH_SYMBOL, r"\Pi", requires_math=True),
    0x03A3: GlyphMapping(MappedKind.MATH_SYMBOL, r"\Sigma", requires_math=True),
    0x03A4: GlyphMapping(MappedKind.MATH_SYMBOL, "T", requires_math=True, is_greek_lookalike=True),
    0x03A6: GlyphMapping(MappedKind.MATH_SYMBOL, r"\Phi", requires_math=True),
    0x03A8: GlyphMapping(MappedKind.MATH_SYMBOL, r"\Psi", requires_math=True),
    0x2126: GlyphMapping(MappedKind.MATH_SYMBOL, r"\Omega", requires_math=True),  # Ohm sign -> Omega
    0x2206: GlyphMapping(MappedKind.MATH_SYMBOL, r"\Delta", requires_math=True),  # Increment -> Delta
    # Lowercase Greek (preserving varphi vs phi distinction)
    0x03B1: GlyphMapping(MappedKind.MATH_SYMBOL, r"\alpha", requires_math=True),
    0x03B2: GlyphMapping(MappedKind.MATH_SYMBOL, r"\beta", requires_math=True),
    0x03B3: GlyphMapping(MappedKind.MATH_SYMBOL, r"\gamma", requires_math=True),
    0x03B4: GlyphMapping(MappedKind.MATH_SYMBOL, r"\delta", requires_math=True),
    0x03B5: GlyphMapping(MappedKind.MATH_SYMBOL, r"\varepsilon", requires_math=True),
    0x03B7: GlyphMapping(MappedKind.MATH_SYMBOL, r"\eta", requires_math=True),
    0x03BB: GlyphMapping(MappedKind.MATH_SYMBOL, r"\lambda", requires_math=True),
    0x03BD: GlyphMapping(MappedKind.MATH_SYMBOL, r"\nu", requires_math=True),
    0x03BE: GlyphMapping(MappedKind.MATH_SYMBOL, r"\xi", requires_math=True),
    0x03BF: GlyphMapping(MappedKind.MATH_SYMBOL, "o", requires_math=True, is_greek_lookalike=True),
    0x03C0: GlyphMapping(MappedKind.MATH_SYMBOL, r"\pi", requires_math=True),
    0x03C1: GlyphMapping(MappedKind.MATH_SYMBOL, r"\rho", requires_math=True),
    0x03C3: GlyphMapping(MappedKind.MATH_SYMBOL, r"\sigma", requires_math=True),
    0x03C4: GlyphMapping(MappedKind.MATH_SYMBOL, r"\tau", requires_math=True),
    0x03C6: GlyphMapping(MappedKind.MATH_SYMBOL, r"\varphi", requires_math=True),
    0x03C8: GlyphMapping(MappedKind.MATH_SYMBOL, r"\psi", requires_math=True),
    0x03C9: GlyphMapping(MappedKind.MATH_SYMBOL, r"\omega", requires_math=True),
    0x03D5: GlyphMapping(MappedKind.MATH_SYMBOL, r"\phi", requires_math=True),
    # Arrows
    0x2191: GlyphMapping(MappedKind.MATH_RELATION, r"\uparrow", requires_math=True),
    0x2192: GlyphMapping(MappedKind.MATH_RELATION, r"\to", requires_math=True),
    0x2193: GlyphMapping(MappedKind.MATH_RELATION, r"\downarrow", requires_math=True),
    0x2194: GlyphMapping(MappedKind.MATH_RELATION, r"\leftrightarrow", requires_math=True),
    0x21D0: GlyphMapping(MappedKind.MATH_RELATION, r"\Leftarrow", requires_math=True),
    0x21D1: GlyphMapping(MappedKind.MATH_RELATION, r"\Uparrow", requires_math=True),
    0x21D2: GlyphMapping(MappedKind.MATH_RELATION, r"\Rightarrow", requires_math=True),
    0x21D4: GlyphMapping(MappedKind.MATH_RELATION, r"\Leftrightarrow", requires_math=True),
    # Logic, set theory, relations, operators
    0x2200: GlyphMapping(MappedKind.MATH_OPERATOR, r"\forall", requires_math=True),
    0x2202: GlyphMapping(MappedKind.MATH_SYMBOL, r"\partial", requires_math=True),
    0x2203: GlyphMapping(MappedKind.MATH_OPERATOR, r"\exists", requires_math=True),
    0x2205: GlyphMapping(MappedKind.MATH_SYMBOL, r"\emptyset", requires_math=True),
    0x2208: GlyphMapping(MappedKind.MATH_RELATION, r"\in", requires_math=True),
    0x2209: GlyphMapping(MappedKind.MATH_RELATION, r"\notin", requires_math=True),
    0x220F: GlyphMapping(MappedKind.MATH_OPERATOR, r"\prod", requires_math=True),
    0x2212: GlyphMapping(MappedKind.MATH_OPERATOR, "-", requires_math=True),
    0x2217: GlyphMapping(MappedKind.MATH_OPERATOR, r"\ast", requires_math=True),
    0x2227: GlyphMapping(MappedKind.MATH_OPERATOR, r"\wedge", requires_math=True),
    0x2228: GlyphMapping(MappedKind.MATH_OPERATOR, r"\vee", requires_math=True),
    0x2229: GlyphMapping(MappedKind.MATH_OPERATOR, r"\cap", requires_math=True),
    0x222A: GlyphMapping(MappedKind.MATH_OPERATOR, r"\cup", requires_math=True),
    0x222B: GlyphMapping(MappedKind.MATH_OPERATOR, r"\int", requires_math=True),
    0x2245: GlyphMapping(MappedKind.MATH_RELATION, r"\cong", requires_math=True),
    0x2260: GlyphMapping(MappedKind.MATH_RELATION, r"\neq", requires_math=True),
    0x2261: GlyphMapping(MappedKind.MATH_RELATION, r"\equiv", requires_math=True),
    0x2264: GlyphMapping(MappedKind.MATH_RELATION, r"\le", requires_math=True),
    0x2265: GlyphMapping(MappedKind.MATH_RELATION, r"\ge", requires_math=True),
    0x2286: GlyphMapping(MappedKind.MATH_RELATION, r"\subseteq", requires_math=True),
    0x2295: GlyphMapping(MappedKind.MATH_OPERATOR, r"\oplus", requires_math=True),
    0x2297: GlyphMapping(MappedKind.MATH_OPERATOR, r"\otimes", requires_math=True),
    0x22A5: GlyphMapping(MappedKind.MATH_SYMBOL, r"\bot", requires_math=True),
    0x2329: GlyphMapping(MappedKind.MATH_DELIMITER, r"\langle", requires_math=True),
    0x232A: GlyphMapping(MappedKind.MATH_DELIMITER, r"\rangle", requires_math=True),
    # QED diamond marker
    0x2666: GlyphMapping(MappedKind.QED, r"\blacklozenge", requires_math=True),
    # Apple Symbol Private Use Area (PUA) extensible pieces verified on pp. 106, 199, 233, 234
    0xF8E7: GlyphMapping(MappedKind.PUA_TURNSTILE_LEFT, r"\mid", requires_math=True),
    0xF8EE: GlyphMapping(MappedKind.MATH_DELIMITER, r"\lceil", requires_math=True),
    0xF8F0: GlyphMapping(MappedKind.MATH_DELIMITER, r"\lfloor", requires_math=True),
    0xF8F9: GlyphMapping(MappedKind.MATH_DELIMITER, r"\rceil", requires_math=True),
    0xF8FB: GlyphMapping(MappedKind.MATH_DELIMITER, r"\rfloor", requires_math=True),
    0xF8FA: GlyphMapping(MappedKind.PUA_TURNSTILE_RIGHT, "-", requires_math=True),
}

# Non-ASCII characters observed in Times-Roman / Times-Italic / Times-Bold
TIMES_NON_ASCII_TEXT: dict[int, str] = {
    0x00A0: " ",
    0x00A7: r"\S{}",
    0x00E0: r"\`{a}",
    0x00E9: r"\'{e}",
    0x00F6: r"\"{o}",
    0x2013: "--",
    0x2014: "---",
    0x2018: "`",
    0x2019: "'",
    0x201C: "``",
    0x201D: "''",
    0x2020: r"$\dagger$",
    0x2026: r"\dots{}",
}

TIMES_NON_ASCII_MATH: dict[int, str] = {
    0x00A0: " ",
    0x00A7: r"\S",
    0x00E0: r"\text{\`{a}}",
    0x00E9: r"\text{\'{e}}",
    0x00F6: r"\text{\"{o}}",
    0x02DA: r"\circ",
    0x2013: "-",
    0x2014: "-",
    0x2018: "'",
    0x2019: "'",
    0x201C: r"\text{``}",
    0x201D: r"\text{''}",
    0x2020: r"\dagger",
    0x2026: r"\dots",
}

_LATEX_TEXT_ESCAPES: dict[str, str] = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "&": r"\&",
    "#": r"\#",
    "%": r"\%",
    "_": r"\_",
    "^": r"\textasciicircum{}",
    "~": r"\textasciitilde{}",
    "<": r"\textless{}",
    ">": r"\textgreater{}",
    "|": r"\textbar{}",
}


def escape_latex_text(s: str) -> str:
    """Escape plain prose text safely for pdflatex."""
    out: list[str] = []
    for ch in s:
        cp = ord(ch)
        if cp in TIMES_NON_ASCII_TEXT:
            out.append(TIMES_NON_ASCII_TEXT[cp])
        elif ch in _LATEX_TEXT_ESCAPES:
            out.append(_LATEX_TEXT_ESCAPES[ch])
        elif 0x20 <= cp <= 0x7E:
            out.append(ch)
        elif ch in ("\n", "\t"):
            out.append(" ")
        else:
            out.append(f"\\text{{[U+{cp:04X}]}}")
    return "".join(out)


def map_glyph(glyph: Glyph) -> GlyphMapping:
    """Deterministically map a source Glyph to its semantic LaTeX representation."""
    cp = glyph.codepoint
    if glyph.is_symbol:
        mapped = SYMBOL_LATEX_MAP.get(cp)
        if mapped is not None:
            return mapped
        return GlyphMapping(
            MappedKind.UNRESOLVED,
            "",
            reason=f"unmapped_symbol_U+{cp:04X}",
        )

    # MacRoman U+02DA ring above in Times-Roman / Times-Italic -> composition \circ
    if cp == 0x02DA:
        return GlyphMapping(MappedKind.COMPOSITION, r"\circ", requires_math=True)

    # Dagger in Times
    if cp == 0x2020:
        return GlyphMapping(MappedKind.MATH_SYMBOL, r"\dagger", requires_math=True)

    if cp == 0x0020 or cp == 0x00A0:
        return GlyphMapping(MappedKind.WHITESPACE, " ")

    if cp in TIMES_NON_ASCII_TEXT:
        return GlyphMapping(MappedKind.TEXT, TIMES_NON_ASCII_TEXT[cp], requires_math=False)

    if 0x21 <= cp <= 0x7E:
        return GlyphMapping(MappedKind.TEXT, glyph.char, requires_math=False)

    if cp < 0x20:
        return GlyphMapping(MappedKind.EXCLUDED_CONTROL, "", reason=f"control_char_0x{cp:02x}")

    return GlyphMapping(
        MappedKind.UNRESOLVED,
        "",
        reason=f"unmapped_font_{glyph.font}_U+{cp:04X}",
    )
