"""Deterministic mathematical AST parser operating on VisualLines and glyph geometry."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pdf2latex.fonts import MappedKind, escape_latex_text, map_glyph
from pdf2latex.geometry import LineGlyph, OverbraceRegion, ScriptRole, VisualLine
from pdf2latex.mathematics.ast import (
    IdentifierNode,
    InferenceRuleNode,
    InlineMathNode,
    MathNode,
    OverbraceNode,
    ScriptNode,
    SequenceNode,
    SymbolNode,
    TextSegment,
    UnderlineNode,
)
from pdf2latex.model import Disposition, Glyph
from pdf2latex.profile import BookProfile

_COMMON_SHORT_ENGLISH = {
    "a", "A", "I", "an", "as", "at", "be", "by", "do", "go", "if", "in", "is",
    "it", "no", "of", "on", "or", "so", "to", "up", "us", "we",
    "If", "In", "Is", "It", "No", "Of", "On", "Or", "So", "To", "We", "By", "As", "At", "An",
    "all", "and", "any", "are", "but", "can", "def", "for", "has", "its", "let", "may", "not",
    "now", "one", "our", "out", "put", "say", "see", "set", "the", "two", "use", "via", "way", "who",
    "All", "And", "Any", "But", "For", "Let", "May", "Not", "Now", "One", "Our", "See", "Set", "The", "Two",
    "iff", "i.e.", "e.g.", "cf.", "etc.", "w.r.t.", "p.o.set", "p.o.sets", "l.u.b.", "g.l.b.",
    "n.f.", "c.p.o.", "c.p.o.'s", "l.h.s.", "r.h.s.", "r.e.",
}

_SIDE_COMMENT_STARTERS = {
    "by", "where", "if", "for", "since", "via", "with", "when", "as", "and", "or",
    "using", "from", "because", "assuming", "provided", "whenever",
}

_DOTTED_ABBREV_RE = re.compile(
    r"^(?:i\.\s*e\.|e\.\s*g\.|w\.r\.t\.|w\.t\.t\.|l\.u\.b\.|g\.l\.b\.|c\.p\.o\.|p\.e\.r\.|p\.o\.set[s]?|r\.e\.|n\.f\.|l\.h\.s\.|r\.h\.s\.|cf\.|etc\.|def\.|N\.B\.|M\.I\.T\.)(?:'s|’s|s)?",
    re.IGNORECASE,
)

# English words that can NEVER follow the indefinite article "a" — when "a" precedes one of these,
# it is a mathematical variable ($a$), not the English article!
_NOT_AFTER_ARTICLE_A = {
    "and", "or", "to", "in", "is", "are", "be", "has", "have", "of", "for", "with", "via",
    "iff", "then", "from", "by", "on", "at", "into", "onto", "that", "which", "such", "as",
    "commutes", "satisfies", "represents", "defines", "gives", "yields", "maps", "takes",
}

_BEFORE_ARTICLE_A = {
    "is", "be", "as", "of", "for", "with", "by", "in", "to", "has", "have", "gives", "being",
    "called", "define", "defines", "let", "such", "every", "exists", "using", "via", "from",
    "into", "onto", "not", "only", "that", "which", "there", "contains", "forms", "induces",
    "determines", "assigns", "obtain", "obtains", "exists", "exist", "if", "then", "when",
    "where", "since", "and", "or", "also", "just", "simply", "actually", "indeed", "thus",
    "hence", "namely", "means", "represents", "denotes", "becomes", "yields", "provides",
    "construct", "constructs", "consider", "given", "take", "takes", "fix", "pick", "choose",
}

_MATH_IDENTIFIERS = {
    "id", "Id", "dom", "cod", "Ob", "Mor", "Hom", "hom", "eval", "fst", "snd", "FST", "SND",
    "Fst", "Snd", "cur", "app", "exp", "proj", "sup", "inf", "min", "max", "div", "nil",
    "cons", "push", "swap", "ex", "nf", "FV", "Tp", "Term", "DOM", "COD", "COMP", "ID",
    "PROJ", "PR", "EN", "ER", "assoc", "exch", "ins", "inc",
}


@dataclass
class _Atom:
    """Intermediate geometric token on a line before prose/math segmentation."""

    kind: str  # "word", "math", "punct", "space", "qed"
    x0: float
    x1: float
    text: str = ""
    node: MathNode | None = None
    bold: bool = False
    italic: bool = False
    underlined: bool = False
    glyphs: list[Glyph] = field(default_factory=list)
    force_math: bool = False
    has_script: bool = False


def _glyph_to_math_node(g: Glyph) -> MathNode | None:
    m = map_glyph(g)
    if m.kind == MappedKind.EXCLUDED_CONTROL:
        g.mark(Disposition.EXCLUDED, m.reason)
        return None
    if m.kind == MappedKind.WHITESPACE:
        g.mark(Disposition.EXCLUDED, "math_whitespace")
        return None
    if m.kind == MappedKind.QED:
        g.mark(Disposition.EMITTED, "qed_marker")
        return SymbolNode(r"\blacklozenge", kind="symbol", glyph_ids=[g.glyph_id])

    g.mark(Disposition.EMITTED, "math_glyph")
    if g.is_symbol or m.requires_math:
        node: MathNode = SymbolNode(m.latex, kind=m.kind.value, glyph_ids=[g.glyph_id])
    elif g.is_sans and g.char.isalnum():
        node = IdentifierNode(g.char, style="sf", glyph_ids=[g.glyph_id])
    elif g.is_bold and g.char.isalnum():
        node = IdentifierNode(g.char, style="bf", glyph_ids=[g.glyph_id])
    elif g.is_mono and g.char.isalnum():
        node = IdentifierNode(g.char, style="tt", glyph_ids=[g.glyph_id])
    else:
        ch = g.char
        if ch == "_":
            node = SymbolNode(r"\_", kind="symbol", glyph_ids=[g.glyph_id])
        elif ch in ("{", "}"):
            node = SymbolNode("\\" + ch, kind="delimiter", glyph_ids=[g.glyph_id])
        elif ch == "#":
            node = SymbolNode(r"\#", kind="symbol", glyph_ids=[g.glyph_id])
        elif ch == "%":
            node = SymbolNode(r"\%", kind="symbol", glyph_ids=[g.glyph_id])
        elif ch == "&":
            node = SymbolNode(r"\&", kind="symbol", glyph_ids=[g.glyph_id])
        elif ch == "$":
            node = SymbolNode(r"\$", kind="symbol", glyph_ids=[g.glyph_id])
        elif ch == "~":
            node = SymbolNode(r"\sim", kind="operator", glyph_ids=[g.glyph_id])
        elif ch == "^":
            node = SymbolNode(r"\hat{}", kind="symbol", glyph_ids=[g.glyph_id])
        elif ch == "\\":
            node = SymbolNode(r"\setminus", kind="operator", glyph_ids=[g.glyph_id])
        elif ord(ch) in (0x2013, 0x2014):
            node = SymbolNode("-", kind="operator", glyph_ids=[g.glyph_id])
        elif ord(ch) == 0x2026:
            node = SymbolNode(r"\dots", kind="symbol", glyph_ids=[g.glyph_id])
        elif ord(ch) in (0x2018, 0x2019):
            node = SymbolNode("'", kind="symbol", glyph_ids=[g.glyph_id])
        elif ch == '"':
            node = SymbolNode("''", kind="symbol", glyph_ids=[g.glyph_id])
        elif ord(ch) in (0x201C, 0x201D):
            node = SymbolNode(r"\text{''}" if ord(ch) == 0x201D else r"\text{``}", kind="symbol", glyph_ids=[g.glyph_id])
        elif ch == "<" and g.underlined:
            return SymbolNode(r"\le", kind="relation", glyph_ids=[g.glyph_id])
        elif ch == ">" and g.underlined:
            return SymbolNode(r"\ge", kind="relation", glyph_ids=[g.glyph_id])
        elif ch.isalnum():
            node = IdentifierNode(ch, style="normal", glyph_ids=[g.glyph_id])
        else:
            node = SymbolNode(ch, kind="symbol", glyph_ids=[g.glyph_id])
    if g.underlined:
        node = UnderlineNode(node)
    return node


def _is_mapsto_context(glyphs: list[LineGlyph], idx: int) -> bool:
    """Distinguish makeshift Word 5.1 `|_` for `\\mapsto` (e.g. `x |_ f(x,_)`, `a |_ a°`, `d |_ c_d`, `p |_ s(n,p)`)
    from sequent/realizability turnstile `\\vdash`."""
    # Check preceding non-space text on the same line
    prefix = "".join(lg.glyph.char for lg in glyphs[:idx])
    if any(kw in prefix.lower() for kw in ("map ", "function ", "defined by ", "the map", "the function")):
        return True
    # Check immediately preceding token
    p = idx - 1
    while p >= 0 and not glyphs[p].glyph.char.strip():
        p -= 1
    if p >= 0 and glyphs[p].glyph.char in ("x", "a", "d", "p", "b") and (p == 0 or not glyphs[p - 1].glyph.char.isalnum()):
        # Ensure it's NOT realizability `p |_A a` (which has a subscript directly after `|_`) or `m |_ <...>`
        nxt_after = idx + 2
        if nxt_after < len(glyphs) and glyphs[nxt_after].role == ScriptRole.SUB:
            return False
        if p >= 1 and glyphs[p - 1].glyph.char in ("\u2200", "\u2203"):
            return False
        if glyphs[p].glyph.char in ("x", "a", "d") or "s(" in "".join(lg.glyph.char for lg in glyphs[idx + 2 : idx + 8]):
            return True
    return False


def _collect_nested_script_run(
    glyphs: list[LineGlyph],
    start: int,
    role: ScriptRole,
) -> tuple[list[LineGlyph], int]:
    """Collect a SUB or SUP script run starting at `start`, recovering Word 5.1 nested scripts
    (e.g. superscript inside subscript `[M]_{\\Delta\\cup\\{x^\\tau\\}}`, `\\id_{b^a}`, `_{B^A\\times A}`,
    `(\\tau_{a^\\circ})^{-1}`, or subscript inside superscript `c_0^{c_0}`, `H^{G_0}`, `A_\\tau^{A_\\sigma}`)."""
    n = len(glyphs)
    i = start
    run: list[LineGlyph] = []
    delim_depth = 0
    _NESTED_SUP_CHARS = frozenset(("a", "b", "T", "\u03a9", "\u03c3", "\u03c4"))

    while i < n:
        lg = glyphs[i]
        g = lg.glyph
        # Stop before raised `_` starting a `\multimap` (`__o`)
        if g.char == "_" and role == ScriptRole.SUP and lg.role == ScriptRole.SUP:
            k_mm = i
            while k_mm < n and glyphs[k_mm].glyph.char == "_" and glyphs[k_mm].role == ScriptRole.SUP:
                k_mm += 1
            if k_mm < n and glyphs[k_mm].glyph.char == "o" and glyphs[k_mm].glyph.bbox.x0 - glyphs[k_mm - 1].glyph.bbox.x1 <= 4.0:
                break

        if lg.role == role:
            if g.char in ("{", "(", "["):
                delim_depth += 1
            elif g.char in ("}", ")", "]"):
                delim_depth = max(0, delim_depth - 1)
            run.append(LineGlyph(glyph=g, role=ScriptRole.MAIN, dy_from_baseline=0.0))
            i += 1
            continue

        if lg.role == ScriptRole.MAIN and run and g.char.strip():
            gap = g.bbox.x0 - run[-1].glyph.bbox.x1
            if role == ScriptRole.SUB:
                # Case A: Inside an unclosed delimiter (`{`, `(`, `[`) in a subscript, MAIN glyphs
                # before the next SUB glyph are nested superscripts (e.g. `[M]_{\Delta\cup\{x^\tau\}}`, `t_{G(\Omega^e)}`)
                if delim_depth > 0 and gap <= 6.0 and g.char.isalnum():
                    k = i
                    while (
                        k < n
                        and k - i < 4
                        and glyphs[k].role == ScriptRole.MAIN
                        and (glyphs[k].glyph.char.isalnum() or glyphs[k].glyph.char in ("+", "-", "'"))
                    ):
                        k += 1
                    if k > i and k < n and glyphs[k].role == ScriptRole.SUB:
                        for m_idx in range(i, k):
                            run.append(LineGlyph(glyph=glyphs[m_idx].glyph, role=ScriptRole.SUP, dy_from_baseline=-3.0))
                        i = k
                        continue
                # Case B: Unshifted touching `°` (U+00B0 at main baseline `abs(dy) <= 1.2`, NOT `+3pt` composition `\circ`!)
                # after a subscript base when NOT followed by an operand (`(\tau_{a^\circ})^{-1}`, `(\varphi_{a^\circ})^{-1}`)
                if (
                    g.codepoint == 0x00B0
                    and abs(lg.dy_from_baseline) <= 1.2
                    and gap <= 2.5
                    and run[-1].glyph.char.isalpha()
                    and (i + 1 >= n or glyphs[i + 1].glyph.char in (")", "]", "}", ",", ".", ";", ":", "=", "\u2192") or not glyphs[i + 1].glyph.char.strip())
                ):
                    run.append(LineGlyph(glyph=g, role=ScriptRole.SUP, dy_from_baseline=-3.0))
                    i += 1
                    continue
                # Case C: 1-2 touching alphanumeric MAIN glyph(s) followed directly (no operator/space!)
                # by more SUB glyphs (`_{B^A\times A}`, `_{F^T(c)}`, `_{U^T(c,\alpha)}`)
                if gap <= 2.0 and g.char.isalnum():
                    k = i
                    while (
                        k < n
                        and k - i < 2
                        and glyphs[k].role == ScriptRole.MAIN
                        and glyphs[k].glyph.char.isalnum()
                        and (k == i or glyphs[k].glyph.bbox.x0 - glyphs[k - 1].glyph.bbox.x1 <= 1.8)
                    ):
                        k += 1
                    if (
                        k > i
                        and k < n
                        and glyphs[k].role == ScriptRole.SUB
                        and glyphs[k].glyph.char.strip()
                        and glyphs[k].glyph.bbox.x0 - glyphs[k - 1].glyph.bbox.x1 <= 2.5
                    ):
                        for m_idx in range(i, k):
                            run.append(LineGlyph(glyph=glyphs[m_idx].glyph, role=ScriptRole.SUP, dy_from_baseline=-3.0))
                        i = k
                        continue
                # Case D: Trailing touching nested superscript on a subscript base (`\id_{b^a}`, `\id_{\cat{C}^T}`, `\id_{\Omega^\Omega}`, `\proj_{c_0^\sigma}`)
                if (
                    gap <= 1.6
                    and run[-1].glyph.char.isalnum()
                    and g.char in _NESTED_SUP_CHARS
                    and (i + 1 >= n or not glyphs[i + 1].glyph.char.isalnum() or glyphs[i + 1].role != ScriptRole.MAIN)
                ):
                    run.append(LineGlyph(glyph=g, role=ScriptRole.SUP, dy_from_baseline=-3.0))
                    i += 1
                    continue
            else:  # role == ScriptRole.SUP
                # Case E: Touching digit(s) after a superscript letter/Greek (`c_0^{c_0}`, `H^{G_0}`, `R_0^{R_0}`, `x_1^{\sigma_1}`)
                if gap <= 2.2 and run[-1].glyph.char.isalpha() and g.char.isdigit():
                    k = i
                    while k < n and glyphs[k].role == ScriptRole.MAIN and glyphs[k].glyph.char.isdigit() and (k == i or glyphs[k].glyph.bbox.x0 - glyphs[k - 1].glyph.bbox.x1 <= 1.8):
                        run.append(LineGlyph(glyph=glyphs[k].glyph, role=ScriptRole.SUB, dy_from_baseline=3.0))
                        k += 1
                    i = k
                    continue
                # Case F: Touching Greek `\sigma`/`\tau` after capital superscript letter (`A_\tau^{A_\sigma}`)
                if (
                    gap <= 2.0
                    and run[-1].glyph.char.isupper()
                    and g.char in ("\u03c3", "\u03c4")
                    and (i + 1 >= n or not glyphs[i + 1].glyph.char.isalnum() or glyphs[i + 1].role != ScriptRole.MAIN)
                ):
                    run.append(LineGlyph(glyph=g, role=ScriptRole.SUB, dy_from_baseline=3.0))
                    i += 1
                    continue
                # Case G: 1-2 touching alphanumeric MAIN glyph(s) followed directly by more SUP glyphs (`p_1^*(f)^{p_2^*(f)}`)
                if gap <= 2.0 and run[-1].glyph.char.isalpha() and g.char.isalnum():
                    k = i
                    while (
                        k < n
                        and k - i < 2
                        and glyphs[k].role == ScriptRole.MAIN
                        and glyphs[k].glyph.char.isalnum()
                        and (k == i or glyphs[k].glyph.bbox.x0 - glyphs[k - 1].glyph.bbox.x1 <= 1.8)
                    ):
                        k += 1
                    if (
                        k > i
                        and k < n
                        and glyphs[k].role == ScriptRole.SUP
                        and glyphs[k].glyph.char.strip()
                        and glyphs[k].glyph.bbox.x0 - glyphs[k - 1].glyph.bbox.x1 <= 2.5
                    ):
                        for m_idx in range(i, k):
                            run.append(LineGlyph(glyph=glyphs[m_idx].glyph, role=ScriptRole.SUB, dy_from_baseline=3.0))
                        i = k
                        continue
        break

    return run, i


def _build_math_sequence(glyphs: list[LineGlyph], profile: BookProfile) -> MathNode:
    """Parse a slice of LineGlyphs in pure math mode into a structured MathNode."""
    nodes: list[MathNode] = []
    i = 0
    n = len(glyphs)
    # Track quantifier header state (0=none, 1=just saw \forall/\exists, 2=var read, 3=rel read, 4=domain read)
    # so source whitespace separating a quantifier block from the formula body becomes explicit `\,`!
    quant_state = 0
    quant_depth = 0
    _QUANT_CHARS = ("\u2200", "\u2203")
    _QUANT_REL_CHARS = ("\u2208", "\u2286", "\u2282", ":")
    _DOMAIN_CONT_CHARS = (",", "\u00d7", "\u2297", "\u2295", "\u222a", "\u2229", "\u2192", "[", "'", "\u2019", ")", "]", "}", ".", ";", ":", "+", "-")

    while i < n:
        lg = glyphs[i]
        g = lg.glyph
        m = map_glyph(g)

        if m.kind == MappedKind.EXCLUDED_CONTROL:
            g.mark(Disposition.EXCLUDED, m.reason)
            i += 1
            continue
        if m.kind == MappedKind.WHITESPACE:
            g.mark(Disposition.EXCLUDED, "math_whitespace")
            # Consume consecutive whitespace and check if a quantifier block just ended
            j_ws = i + 1
            while j_ws < n and map_glyph(glyphs[j_ws].glyph).kind == MappedKind.WHITESPACE:
                glyphs[j_ws].glyph.mark(Disposition.EXCLUDED, "math_whitespace")
                j_ws += 1
            if quant_state in (2, 4) and quant_depth == 0 and j_ws < n:
                nxt_lg = glyphs[j_ws]
                nxt_ch = nxt_lg.glyph.char
                if nxt_lg.role == ScriptRole.MAIN:
                    if quant_state == 2 and nxt_ch not in _QUANT_REL_CHARS and nxt_ch not in (",", "'", "\u2019", ".", ";", ")", "]", "}"):
                        nodes.append(SymbolNode(r"\,", kind="space"))
                        quant_state = 0
                    elif quant_state == 4 and nxt_ch not in _DOMAIN_CONT_CHARS:
                        nodes.append(SymbolNode(r"\,", kind="space"))
                        quant_state = 0
            i = j_ws
            continue

        # Multi-glyph operators: Apple PUA turnstile (either order or `|\uf8e7`), ASCII `|-` / `|_` / `|__`, linear multimap `—o`
        if m.kind in (MappedKind.PUA_TURNSTILE_LEFT, MappedKind.PUA_TURNSTILE_RIGHT) and i + 1 < n:
            m2 = map_glyph(glyphs[i + 1].glyph)
            if {m.kind, m2.kind} == {MappedKind.PUA_TURNSTILE_LEFT, MappedKind.PUA_TURNSTILE_RIGHT}:
                g.mark(Disposition.COMBINED, "pua_turnstile")
                glyphs[i + 1].glyph.mark(Disposition.COMBINED, "pua_turnstile")
                nodes.append(SymbolNode(r"\vdash", kind="relation", glyph_ids=[g.glyph_id, glyphs[i + 1].glyph.glyph_id]))
                i += 2
                continue
        if g.char == "|" and i + 1 < n and map_glyph(glyphs[i + 1].glyph).kind == MappedKind.PUA_TURNSTILE_LEFT:
            if glyphs[i + 1].glyph.bbox.x0 - g.bbox.x1 <= 5.0:
                g.mark(Disposition.COMBINED, "pua_turnstile")
                glyphs[i + 1].glyph.mark(Disposition.COMBINED, "pua_turnstile")
                nodes.append(SymbolNode(r"\vdash", kind="relation", glyph_ids=[g.glyph_id, glyphs[i + 1].glyph.glyph_id]))
                i += 2
                continue
        if g.char == "|" and i + 1 < n and (
            glyphs[i + 1].glyph.char in ("-", "\u2013", "\u2014", "\u2212")
            or (glyphs[i + 1].glyph.char == "_" and glyphs[i + 1].role == ScriptRole.SUP)
        ):
            if glyphs[i + 1].glyph.bbox.x0 - g.bbox.x1 <= 5.0:
                j_ts = i + 2
                used_ts = [g, glyphs[i + 1].glyph]
                is_raised_us = glyphs[i + 1].glyph.char == "_" and glyphs[i + 1].role == ScriptRole.SUP
                # Consume second raised `_` in `|__` (Ch 12) so it never leaks as `^{\_}`
                if (
                    is_raised_us
                    and j_ts < n
                    and glyphs[j_ts].glyph.char == "_"
                    and glyphs[j_ts].role == ScriptRole.SUP
                    and glyphs[j_ts].glyph.bbox.x0 - used_ts[-1].bbox.x1 <= 3.0
                ):
                    used_ts.append(glyphs[j_ts].glyph)
                    j_ts += 1
                sym_tex = r"\mapsto" if (is_raised_us and len(used_ts) == 2 and _is_mapsto_context(glyphs, i)) else r"\vdash"
                for xg in used_ts:
                    xg.mark(Disposition.COMBINED, "ascii_turnstile")
                nodes.append(SymbolNode(sym_tex, kind="relation", glyph_ids=[xg.glyph_id for xg in used_ts]))
                i = j_ts
                continue
        if g.char in ("\u2013", "\u2014") and i + 1 < n and glyphs[i + 1].glyph.char == "o":
            if glyphs[i + 1].glyph.bbox.x0 - g.bbox.x1 <= 3.0:
                g.mark(Disposition.COMBINED, "linear_multimap")
                glyphs[i + 1].glyph.mark(Disposition.COMBINED, "linear_multimap")
                nodes.append(SymbolNode(r"\multimap", kind="relation", glyph_ids=[g.glyph_id, glyphs[i + 1].glyph.glyph_id]))
                i += 2
                continue
        # Linear implication in Word 5.1: 1-2 raised underscores `_` (or underlined `_`) followed by `o`
        if g.char == "_" and (lg.role == ScriptRole.SUP or g.underlined):
            j = i
            us_glyphs: list[Glyph] = []
            while j < n and glyphs[j].glyph.char == "_" and (glyphs[j].role == ScriptRole.SUP or glyphs[j].glyph.underlined) and len(us_glyphs) < 3:
                us_glyphs.append(glyphs[j].glyph)
                j += 1
            if us_glyphs and j < n and glyphs[j].glyph.char == "o" and (glyphs[j].glyph.bbox.x0 - us_glyphs[-1].bbox.x1 <= 4.0):
                all_mm = us_glyphs + [glyphs[j].glyph]
                for x in all_mm:
                    x.mark(Disposition.COMBINED, "linear_multimap")
                nodes.append(SymbolNode(r"\multimap", kind="relation", glyph_ids=[x.glyph_id for x in all_mm]))
                i = j + 1
                continue

        # Handle sub/superscripts attached to preceding base node
        if lg.role in (ScriptRole.SUB, ScriptRole.SUP):
            role = lg.role
            run, i = _collect_nested_script_run(glyphs, i, role)
            if not run:
                # Re-enter main loop to handle the multimap
                continue
            # A standalone raised dot `.` (ignoring spaces) is a centered dot operator `\cdot` (e.g. `(A, \cdot)`, `\varepsilon \cdot a`)
            non_sp_run = [x for x in run if x.glyph.char.strip()]
            if role == ScriptRole.SUP and len(non_sp_run) == 1 and non_sp_run[0].glyph.char == ".":
                for x in run:
                    if x.glyph.char.strip():
                        x.glyph.mark(Disposition.EMITTED, "math_cdot")
                    else:
                        x.glyph.mark(Disposition.EXCLUDED, "math_whitespace")
                nodes.append(SymbolNode(r"\cdot", kind="operator", glyph_ids=[non_sp_run[0].glyph.glyph_id]))
                continue
            script_expr = _build_math_sequence(run, profile)
            if not nodes:
                base: MathNode = SequenceNode([])
                nodes.append(
                    ScriptNode(
                        base=base,
                        sub=script_expr if role == ScriptRole.SUB else None,
                        sup=script_expr if role == ScriptRole.SUP else None,
                    )
                )
            elif isinstance(nodes[-1], ScriptNode):
                if role == ScriptRole.SUB and nodes[-1].sub is None:
                    nodes[-1].sub = script_expr
                elif role == ScriptRole.SUP and nodes[-1].sup is None:
                    nodes[-1].sup = script_expr
                else:
                    nodes[-1] = ScriptNode(
                        base=nodes[-1],
                        sub=script_expr if role == ScriptRole.SUB else None,
                        sup=script_expr if role == ScriptRole.SUP else None,
                    )
            else:
                nodes[-1] = ScriptNode(
                    base=nodes[-1],
                    sub=script_expr if role == ScriptRole.SUB else None,
                    sup=script_expr if role == ScriptRole.SUP else None,
                )
            continue

        # Collapse contiguous multi-letter alphabetic identifiers of same font/underline (e.g., Ob, id, Set, eval, DOM)
        if not g.is_symbol and g.char.isalpha():
            j = i
            letters: list[Glyph] = []
            while (
                j < n
                and glyphs[j].role == ScriptRole.MAIN
                and not glyphs[j].glyph.is_symbol
                and glyphs[j].glyph.char.isalpha()
                and glyphs[j].glyph.is_bold == g.is_bold
                and glyphs[j].glyph.is_sans == g.is_sans
                and glyphs[j].glyph.underlined == g.underlined
                and (not letters or glyphs[j].glyph.bbox.x0 - letters[-1].bbox.x1 <= 2.2)
            ):
                letters.append(glyphs[j].glyph)
                j += 1
            word = "".join(x.char for x in letters)
            for x in letters:
                x.mark(Disposition.EMITTED, "math_ident")
            if g.is_sans and word in profile.sans_serif_math_tokens:
                node: MathNode = IdentifierNode(word, style="sf", glyph_ids=[x.glyph_id for x in letters])
            elif g.is_bold:
                node = IdentifierNode(word, style="bf", glyph_ids=[x.glyph_id for x in letters])
            elif (
                len(word) >= 2
                and word not in _MATH_IDENTIFIERS
                and (word.islower() or word in _COMMON_SHORT_ENGLISH)
                and (word in _COMMON_SHORT_ENGLISH or len(word) >= 4)
                and not (
                    len(word) <= 2
                    and not (i > 0 and not glyphs[i - 1].glyph.char.strip())
                    and not (j < n and not glyphs[j].glyph.char.strip())
                )
                and not (
                    word in ("in", "out")
                    and j < n
                    and (
                        glyphs[j].glyph.char in ("(", "'", '"', "\u2019", "\u201d")
                        or glyphs[j].role != ScriptRole.MAIN
                    )
                )
            ):
                # Preserve surrounding spaces around English words inside display math via `\text{...}`
                had_space_before = i > 0 and not glyphs[i - 1].glyph.char.strip()
                had_space_after = j < n and not glyphs[j].glyph.char.strip()
                pre_sp = " " if had_space_before else ""
                post_sp = " " if had_space_after else ""
                # Merge cleanly with an immediately preceding `\text{...}` node!
                if (
                    not g.underlined
                    and nodes
                    and isinstance(nodes[-1], SymbolNode)
                    and nodes[-1].kind == "prose_in_math"
                    and nodes[-1].latex.startswith(r"\text{")
                    and nodes[-1].latex.endswith("}")
                ):
                    prev_inner = nodes[-1].latex[6:-1]
                    join_sp = "" if (prev_inner.endswith(" ") or not pre_sp) else " "
                    nodes[-1] = SymbolNode(
                        r"\text{" + prev_inner + join_sp + word + post_sp + "}",
                        kind="prose_in_math",
                        glyph_ids=nodes[-1].glyph_ids + [x.glyph_id for x in letters],
                    )
                    i = j
                    continue
                node = SymbolNode(
                    r"\text{" + pre_sp + word + post_sp + "}",
                    kind="prose_in_math",
                    glyph_ids=[x.glyph_id for x in letters],
                )
            elif len(word) >= 2 and (word in _MATH_IDENTIFIERS or len(word) >= 4):
                node = IdentifierNode(word, style="rm", glyph_ids=[x.glyph_id for x in letters])
            else:
                node = IdentifierNode(word, style="normal", glyph_ids=[x.glyph_id for x in letters])
            if g.underlined:
                node = UnderlineNode(node)
            nodes.append(node)
            if quant_state == 1:
                quant_state = 2
            elif quant_state == 3:
                quant_state = 4
            i = j
            continue

        # Collapse contiguous `...` or `. . .` into `\dots`
        if g.char == "." and i + 2 < n:
            # Check `...` or `. . .`
            dots: list[int] = [i]
            k = i + 1
            while k < n and len(dots) < 3:
                if glyphs[k].glyph.char == " ":
                    k += 1
                elif glyphs[k].glyph.char == "." and glyphs[k].role == ScriptRole.MAIN:
                    dots.append(k)
                    k += 1
                else:
                    break
            if len(dots) == 3:
                gids = []
                for idx in range(i, dots[-1] + 1):
                    glyphs[idx].glyph.mark(Disposition.COMBINED, "math_ellipsis")
                    gids.append(glyphs[idx].glyph.glyph_id)
                nodes.append(SymbolNode(r"\dots", kind="symbol", glyph_ids=gids))
                i = dots[-1] + 1
                continue

        # Collapse contiguous underlined main glyphs of same kind? Individual nodes already handle UnderlineNode.
        nd = _glyph_to_math_node(g)
        if nd is not None:
            # Update quantifier-header state machine for non-alpha symbols/delimiters
            if g.char in _QUANT_CHARS:
                quant_state = 1
                quant_depth = 0
            elif quant_state > 0:
                if g.char in ("(", "[", "{"):
                    quant_depth += 1
                elif g.char in (")", "]", "}"):
                    quant_depth = max(0, quant_depth - 1)
                elif quant_depth == 0:
                    if g.char in _QUANT_REL_CHARS and quant_state in (1, 2):
                        quant_state = 3
                    elif g.char == "," and quant_state == 2:
                        quant_state = 1
                    elif g.char in (".", ";") or (g.char == "," and quant_state == 4):
                        quant_state = 0
                    elif quant_state == 1:
                        quant_state = 2
                    elif quant_state == 3:
                        quant_state = 4

            # Handle trailing `°` (U+00B0) as superscript `^\circ` when it's unary lifting (e.g. a°, e°, _°)
            # i.e. preceded by identifier/underscore and NOT followed by an operand (followed by space, punct, colon, rparen, end)
            if g.codepoint == 0x00B0 and nodes:
                nxt_nonspace = None
                for k in range(i + 1, n):
                    if glyphs[k].glyph.char.strip():
                        nxt_nonspace = glyphs[k].glyph
                        break
                is_lifting = (
                    nxt_nonspace is None
                    or nxt_nonspace.char in (",", ".", ";", ":", ")", "]", "}", "=", "\u2192")
                )
                if is_lifting and not isinstance(nodes[-1], SymbolNode):
                    nodes[-1] = ScriptNode(base=nodes[-1], sup=nd)
                    i += 1
                    continue
            nodes.append(nd)
        i += 1

    # Merge adjacent UnderlineNode items so `\underline{A}\underline{B}` becomes `\underline{AB}`
    merged: list[MathNode] = []
    for nd in nodes:
        if isinstance(nd, UnderlineNode) and merged and isinstance(merged[-1], UnderlineNode):
            prev_body = merged[-1].body
            if isinstance(prev_body, SequenceNode):
                prev_body.items.append(nd.body)
            else:
                merged[-1] = UnderlineNode(SequenceNode([prev_body, nd.body]))
        else:
            merged.append(nd)

    return merged[0] if len(merged) == 1 else SequenceNode(merged)


def _split_display_side_comment(
    items: list[LineGlyph],
) -> tuple[list[LineGlyph], list[LineGlyph]]:
    """Split a display math line into (math_items, side_comment_items) when a wide tab gap
    is followed by an English justification phrase (e.g. `by induction hypothesis`, `if ...`, `where ...`)."""
    non_sp = [(idx, it) for idx, it in enumerate(items) if it.glyph.char.strip()]
    if len(non_sp) < 4:
        return items, []
    for k in range(len(non_sp) - 1):
        idx_a, a = non_sp[k]
        idx_b, b = non_sp[k + 1]
        gap = b.glyph.bbox.x0 - a.glyph.bbox.x1
        if gap >= 5.5:
            tail = items[idx_b:]
            tail_txt = "".join(it.glyph.char for it in tail).strip()
            words = re.findall(r"[A-Za-z]+", tail_txt)
            if words and (
                (gap >= 12.0 and words[0].lower() in _SIDE_COMMENT_STARTERS and (len(words) >= 2 or words[0].lower() in ("where", "if")))
                or (words[0].lower() in ("by", "where", "since", "via") and len(words) >= 2)
            ):
                for gap_idx in range(idx_a + 1, idx_b):
                    items[gap_idx].glyph.mark(Disposition.EXCLUDED, "math_side_comment_gap")
                return items[: idx_a + 1], tail
    return items, []


_LEADING_TAG_FORBIDDEN_NEXT = frozenset(
    "=≅≡≤≥≠⇒⇔→°˚∘+-×⊗∈⊂⊆,;.)]}"
)


def _split_display_leading_tag(
    items: list[LineGlyph],
    profile: BookProfile,
) -> tuple[str | None, list[LineGlyph]]:
    """Split a geometrically separated leading equation tag (e.g. `β).   eval = f`, `(→β)   ...`,
    `(†)   ...`, `(axiom)   ...`) from a display math line and return `(tag_latex, body_items)`.

    Outer tag delimiters (`(`, `)`, `.`) and the horizontal gap after the tag are explicitly marked
    `EXCLUDED`, while inner tag glyphs are mapped/emitted normally to preserve 100% glyph accounting.
    """
    non_sp = [(idx, it) for idx, it in enumerate(items) if it.glyph.char.strip()]
    if len(non_sp) < 4:
        return None, items

    first_idx, first_it = non_sp[0]
    first_ch = first_it.glyph.char
    inner_start_idx: int | None = None
    inner_end_idx: int | None = None
    delim_idxs: list[int] = []
    end_k: int | None = None

    if first_ch == "(":
        # Shape A: parenthesized tag `(...)` (optionally followed by `.`)
        close_k: int | None = None
        for k in range(1, min(len(non_sp) - 1, 15)):
            ch = non_sp[k][1].glyph.char
            if ch == "(":
                break
            if ch == ")":
                close_k = k
                break
        if close_k is not None and close_k >= 2:
            close_idx = non_sp[close_k][0]
            end_k = close_k
            delim_idxs = [first_idx, close_idx]
            if (
                close_k + 1 < len(non_sp)
                and non_sp[close_k + 1][1].glyph.char == "."
                and non_sp[close_k + 1][1].glyph.bbox.x0 - non_sp[close_k][1].glyph.bbox.x1 < 5.0
            ):
                end_k = close_k + 1
                delim_idxs.append(non_sp[end_k][0])
            inner_start_idx = first_idx + 1
            inner_end_idx = close_idx
    elif re.match(r"^[α-ωΑ-Ω]$", first_ch) and first_ch != "\u03bb":
        # Shape B: Greek letter + `).` or `) .` (e.g. `β).   eval = f`, `η) .  Λ = h`)
        if (
            non_sp[1][1].glyph.char == ")"
            and non_sp[1][1].glyph.bbox.x0 - first_it.glyph.bbox.x1 < 5.0
        ):
            end_k = 1
            delim_idxs = [non_sp[1][0]]
            if (
                len(non_sp) >= 4
                and non_sp[2][1].glyph.char == "."
                and non_sp[2][1].glyph.bbox.x0 - non_sp[1][1].glyph.bbox.x1 < 6.0
            ):
                # Also mark any spaces between `)` and `.`
                for sp_i in range(non_sp[1][0] + 1, non_sp[2][0]):
                    delim_idxs.append(sp_i)
                end_k = 2
                delim_idxs.append(non_sp[2][0])
            inner_start_idx = first_idx
            inner_end_idx = non_sp[1][0]
        # Shape C1: Greek letter (+ optional subscript digit) + `.` (e.g. `β.   eval = f`, `β_2.   ...`, `ε_1.   ...`)
        elif (
            non_sp[1][1].glyph.char == "."
            and non_sp[1][1].glyph.bbox.x0 - first_it.glyph.bbox.x1 < 3.5
        ):
            end_k = 1
            delim_idxs = [non_sp[1][0]]
            inner_start_idx = first_idx
            inner_end_idx = non_sp[1][0]
        elif (
            len(non_sp) >= 5
            and re.match(r"^[0-9']$", non_sp[1][1].glyph.char)
            and non_sp[2][1].glyph.char == "."
            and non_sp[1][1].glyph.bbox.x0 - first_it.glyph.bbox.x1 < 3.5
            and non_sp[2][1].glyph.bbox.x0 - non_sp[1][1].glyph.bbox.x1 < 3.5
        ):
            end_k = 2
            delim_idxs = [non_sp[2][0]]
            inner_start_idx = first_idx
            inner_end_idx = non_sp[2][0]
    elif re.match(r"^[a-z]$", first_ch):
        # Shape C2: single lowercase Latin label (+ optional digit/prime) + `.`
        # (e.g. `c0.  ...`, `c1.  ...`, `k.  ...`, `s.  ...`, `g1.  ...`, `h'.  ...`)
        if (
            non_sp[1][1].glyph.char == "."
            and non_sp[1][1].glyph.bbox.x0 - first_it.glyph.bbox.x1 < 3.5
        ):
            end_k = 1
            delim_idxs = [non_sp[1][0]]
            inner_start_idx = first_idx
            inner_end_idx = non_sp[1][0]
        elif (
            len(non_sp) >= 5
            and re.match(r"^[0-9']$", non_sp[1][1].glyph.char)
            and non_sp[2][1].glyph.char == "."
            and non_sp[1][1].glyph.bbox.x0 - first_it.glyph.bbox.x1 < 3.5
            and non_sp[2][1].glyph.bbox.x0 - non_sp[1][1].glyph.bbox.x1 < 3.5
        ):
            end_k = 2
            delim_idxs = [non_sp[2][0]]
            inner_start_idx = first_idx
            inner_end_idx = non_sp[2][0]

    if end_k is None or inner_start_idx is None or inner_end_idx is None or end_k + 2 >= len(non_sp):
        return None, items

    end_idx, end_it = non_sp[end_k]
    nxt_idx, nxt_it = non_sp[end_k + 1]
    gap = nxt_it.glyph.bbox.x0 - end_it.glyph.bbox.x1
    min_gap = 4.0 if end_it.glyph.char == "." and first_ch != "(" else 5.0
    if gap < min_gap:
        return None, items

    inner_items = items[inner_start_idx:inner_end_idx]
    inner_txt = "".join(it.glyph.char for it in inner_items).strip()
    if not inner_txt or len(inner_txt) > 14:
        return None, items
    # Reject tuples `(h',k')`, prose remarks `(Notation: ...)`, `(Informally, ...)`, and equations inside parens
    if any(ch in inner_txt for ch in (",", ":", "=")):
        return None, items

    rest_first = nxt_it.glyph.char
    if rest_first in _LEADING_TAG_FORBIDDEN_NEXT:
        return None, items
    rest_txt = "".join(it.glyph.char for it in items[nxt_idx:]).strip()
    if re.match(r"^(?:and|or)\b", rest_txt):
        return None, items

    # Mark leading whitespace before tag, outer delimiters, and horizontal gap after tag
    for sp_i in range(0, first_idx):
        items[sp_i].glyph.mark(Disposition.EXCLUDED, "math_whitespace")
    for d_i in delim_idxs:
        items[d_i].glyph.mark(Disposition.EXCLUDED, "math_leading_tag_delim")
    for g_i in range(end_idx + 1, nxt_idx):
        items[g_i].glyph.mark(Disposition.EXCLUDED, "math_leading_tag_gap")

    # Format tag as plain text (e.g. `\tag{axiom}`, `\tag{1}`, `\tag{swap}`) when purely upright ASCII,
    # or as math (`\tag{$\beta$}`, `\tag{$\to\beta$}`, `\tag{$\dagger$}`, `\tag{$*$}`) otherwise.
    inner_non_sp = [it for it in inner_items if it.glyph.char.strip()]
    is_plain_text = bool(inner_non_sp) and all(
        it.role == ScriptRole.MAIN
        and "Symbol" not in it.glyph.font
        and re.match(r"^[A-Za-z0-9.-]$", it.glyph.char)
        for it in inner_non_sp
    )
    if is_plain_text:
        for it in inner_items:
            if it.glyph.char.strip():
                it.glyph.mark(Disposition.EMITTED, "math_leading_tag")
            else:
                it.glyph.mark(Disposition.EXCLUDED, "math_whitespace")
        tag_tex = escape_latex_text(inner_txt)
    else:
        from pdf2latex.mathematics.serializer import serialize_math_node

        tag_node = _build_math_sequence(inner_items, profile)
        tag_math = serialize_math_node(tag_node).strip()
        tag_tex = f"${tag_math}$" if tag_math else ""

    if not tag_tex:
        return None, items
    return tag_tex, items[nxt_idx:]


def parse_display_math_line(
    line: VisualLine,
    profile: BookProfile,
    overbraces: list[OverbraceRegion] | None = None,
    overbrace_labels: dict[int, MathNode] | None = None,
    allow_tag: bool = False,
) -> MathNode:
    """Parse an entire VisualLine as a displayed mathematical expression, supporting overbraces,
    leading equation tags (`\\tag{...}`), and trailing side comments."""
    if not overbraces:
        work_items = line.items
        tag_tex: str | None = None
        if allow_tag:
            tag_tex, work_items = _split_display_leading_tag(work_items, profile)
        math_items, side_items = _split_display_side_comment(work_items)
        main_node = _build_math_sequence(math_items, profile)
        parts: list[MathNode] = [main_node]
        if side_items:
            from pdf2latex.mathematics.serializer import serialize_mixed_segments

            side_line = VisualLine(line.page, line.baseline_y, line.bbox, side_items)
            segs, _ = parse_mixed_line(side_line, profile)
            side_tex = serialize_mixed_segments(segs).strip()
            if side_tex:
                parts.append(SymbolNode(rf" \qquad \text{{{side_tex}}}", kind="symbol"))
        if tag_tex:
            parts.append(SymbolNode(rf" \tag{{{tag_tex}}}", kind="symbol"))
        return parts[0] if len(parts) == 1 else SequenceNode(parts)

    # Split line.items into segments inside vs outside each OverbraceRegion
    sorted_obs = sorted(overbraces, key=lambda o: o.span_x0)
    nodes: list[MathNode] = []
    cursor = 0
    items = line.items
    for ob_idx, ob in enumerate(sorted_obs):
        before: list[LineGlyph] = []
        inside: list[LineGlyph] = []
        while cursor < len(items) and items[cursor].glyph.bbox.cx < ob.span_x0 - 2.0:
            before.append(items[cursor])
            cursor += 1
        while cursor < len(items) and items[cursor].glyph.bbox.cx <= ob.span_x1 + 2.0:
            inside.append(items[cursor])
            cursor += 1
        if before:
            nodes.append(_build_math_sequence(before, profile))
        if inside:
            body = _build_math_sequence(inside, profile)
            lbl = overbrace_labels.get(ob_idx) if overbrace_labels else None
            nodes.append(OverbraceNode(body=body, label=lbl))
    if cursor < len(items):
        nodes.append(_build_math_sequence(items[cursor:], profile))
    return nodes[0] if len(nodes) == 1 else SequenceNode(nodes)


def parse_inference_rule_block(
    premise_slices: list[list[LineGlyph]],
    conclusion_slice: list[LineGlyph],
    profile: BookProfile,
    name_text: str | None = None,
    side_text: str | None = None,
) -> InferenceRuleNode:
    """Build a structured InferenceRuleNode from premise and conclusion glyph slices."""
    premises = [_build_math_sequence(sl, profile) for sl in premise_slices if sl]
    conclusion = _build_math_sequence(conclusion_slice, profile) if conclusion_slice else SequenceNode([])
    return InferenceRuleNode(
        premises=premises,
        conclusion=conclusion,
        name=name_text.strip() if name_text else None,
        side_condition=side_text.strip() if side_text else None,
    )


def _collect_trailing_scripts(items: list[LineGlyph], start: int) -> tuple[list[LineGlyph], int]:
    """Collect immediately following SUB/SUP glyphs (including nested baseline-reset scripts inside
    SUB/SUP runs) without eating trailing whitespace or a `\\multimap` (`__o`)."""
    n = len(items)
    j = start
    scripts: list[LineGlyph] = []
    while j < n and items[j].role in (ScriptRole.SUB, ScriptRole.SUP):
        # Stop before raised `_` starting a `\multimap` (`__o`)
        if items[j].glyph.char == "_" and items[j].role == ScriptRole.SUP:
            k_mm = j
            while k_mm < n and items[k_mm].glyph.char == "_" and items[k_mm].role == ScriptRole.SUP:
                k_mm += 1
            if k_mm < n and items[k_mm].glyph.char == "o" and items[k_mm].glyph.bbox.x0 - items[k_mm - 1].glyph.bbox.x1 <= 4.0:
                break
        # Stop before whitespace if next non-space glyph is back on MAIN baseline
        if not items[j].glyph.char.strip():
            k = j
            while k < n and not items[k].glyph.char.strip():
                k += 1
            if k >= n or items[k].role == ScriptRole.MAIN:
                break
            scripts.append(items[j])
            j += 1
            continue
        # Advance using `_collect_nested_script_run` so nested scripts (e.g. `c_0^{c_0}`, `[M]_{\Delta\cup\{x^\tau\}}`,
        # `\id_{b^a}`, `(\tau_{a^\circ})^{-1}`) remain attached to this atom with their original LineGlyphs!
        role = items[j].role
        _run, next_j = _collect_nested_script_run(items, j, role)
        if next_j == j:
            break
        scripts.extend(items[j:next_j])
        j = next_j
    # Never end a script slice with trailing whitespace
    while scripts and not scripts[-1].glyph.char.strip():
        scripts.pop()
        j -= 1
    return scripts, j


def _tokenize_mixed_line(line: VisualLine, profile: BookProfile) -> list[_Atom]:
    """Tokenize a mixed prose/math VisualLine into geometric _Atom units."""
    items = line.items
    n = len(items)
    atoms: list[_Atom] = []
    i = 0

    while i < n:
        lg = items[i]
        g = lg.glyph
        m = map_glyph(g)

        if m.kind == MappedKind.EXCLUDED_CONTROL:
            g.mark(Disposition.EXCLUDED, m.reason)
            i += 1
            continue

        if m.kind == MappedKind.WHITESPACE:
            # Collapse contiguous whitespace into a single space atom
            j = i
            ws: list[Glyph] = []
            while j < n and map_glyph(items[j].glyph).kind == MappedKind.WHITESPACE:
                ws.append(items[j].glyph)
                j += 1
            atoms.append(
                _Atom(
                    kind="space",
                    x0=ws[0].bbox.x0,
                    x1=ws[-1].bbox.x1,
                    text=" ",
                    glyphs=ws,
                )
            )
            i = j
            continue

        if m.kind == MappedKind.QED:
            atoms.append(
                _Atom(
                    kind="qed",
                    x0=g.bbox.x0,
                    x1=g.bbox.x1,
                    text="",
                    glyphs=[g],
                )
            )
            i += 1
            continue

        # Dotted prose abbreviations (`i.e.`, `e.g.`, `c.p.o.'s`, `l.u.b.'s`, `p.o.sets`, `w.r.t.`, `r.e.`, `n.f.`)
        if lg.role == ScriptRole.MAIN and not g.is_symbol and g.char.isalpha():
            lookahead = "".join(it.glyph.char for it in items[i : min(n, i + 12)])
            m_abbr = _DOTTED_ABBREV_RE.match(lookahead)
            if m_abbr:
                abbr_len = len(m_abbr.group(0))
                abbr_slice = items[i : i + abbr_len]
                if all(it.role == ScriptRole.MAIN and not it.glyph.is_symbol for it in abbr_slice):
                    atoms.append(
                        _Atom(
                            kind="word",
                            x0=abbr_slice[0].glyph.bbox.x0,
                            x1=abbr_slice[-1].glyph.bbox.x1,
                            text=m_abbr.group(0),
                            bold=g.is_bold,
                            italic=g.is_italic,
                            underlined=g.underlined,
                            glyphs=[it.glyph for it in abbr_slice],
                        )
                    )
                    i += abbr_len
                    continue

        # Multi-glyph math operators: Apple PUA turnstile (either order or `|\uf8e7`), ASCII `|-` / `|_` / `|__`, linear multimap `—o`
        if m.kind in (MappedKind.PUA_TURNSTILE_LEFT, MappedKind.PUA_TURNSTILE_RIGHT) and i + 1 < n:
            m2 = map_glyph(items[i + 1].glyph)
            if {m.kind, m2.kind} == {MappedKind.PUA_TURNSTILE_LEFT, MappedKind.PUA_TURNSTILE_RIGHT}:
                g2 = items[i + 1].glyph
                g.mark(Disposition.COMBINED, "pua_turnstile")
                g2.mark(Disposition.COMBINED, "pua_turnstile")
                atoms.append(
                    _Atom(
                        kind="math",
                        x0=g.bbox.x0,
                        x1=g2.bbox.x1,
                        node=SymbolNode(r"\vdash", kind="relation", glyph_ids=[g.glyph_id, g2.glyph_id]),
                        glyphs=[g, g2],
                        force_math=True,
                    )
                )
                i += 2
                continue

        if g.char == "|" and i + 1 < n and map_glyph(items[i + 1].glyph).kind == MappedKind.PUA_TURNSTILE_LEFT:
            g2 = items[i + 1].glyph
            if g2.bbox.x0 - g.bbox.x1 <= 5.0:
                g.mark(Disposition.COMBINED, "pua_turnstile")
                g2.mark(Disposition.COMBINED, "pua_turnstile")
                atoms.append(
                    _Atom(
                        kind="math",
                        x0=g.bbox.x0,
                        x1=g2.bbox.x1,
                        node=SymbolNode(r"\vdash", kind="relation", glyph_ids=[g.glyph_id, g2.glyph_id]),
                        glyphs=[g, g2],
                        force_math=True,
                    )
                )
                i += 2
                continue

        if g.char == "|" and i + 1 < n and (
            items[i + 1].glyph.char in ("-", "\u2013", "\u2014", "\u2212")
            or (items[i + 1].glyph.char == "_" and items[i + 1].role == ScriptRole.SUP)
        ):
            g2 = items[i + 1].glyph
            if g2.bbox.x0 - g.bbox.x1 <= 5.0:
                j = i + 2
                used = [g, g2]
                is_raised_us = g2.char == "_" and items[i + 1].role == ScriptRole.SUP
                if (
                    is_raised_us
                    and j < n
                    and items[j].glyph.char == "_"
                    and items[j].role == ScriptRole.SUP
                    and items[j].glyph.bbox.x0 - used[-1].bbox.x1 <= 3.0
                ):
                    used.append(items[j].glyph)
                    j += 1
                sym_tex = r"\mapsto" if (is_raised_us and len(used) == 2 and _is_mapsto_context(items, i)) else r"\vdash"
                for xg in used:
                    xg.mark(Disposition.COMBINED, "ascii_turnstile")
                node: MathNode = SymbolNode(sym_tex, kind="relation", glyph_ids=[xg.glyph_id for xg in used])
                if j < n and items[j].role in (ScriptRole.SUB, ScriptRole.SUP):
                    role = items[j].role
                    srun, j_next = _collect_nested_script_run(items, j, role)
                    used.extend(items[k].glyph for k in range(j, j_next))
                    j = j_next
                    snode = _build_math_sequence(srun, profile)
                    node = ScriptNode(
                        base=node,
                        sub=snode if role == ScriptRole.SUB else None,
                        sup=snode if role == ScriptRole.SUP else None,
                    )
                atoms.append(
                    _Atom(
                        kind="math",
                        x0=used[0].bbox.x0,
                        x1=used[-1].bbox.x1,
                        node=node,
                        glyphs=used,
                        force_math=True,
                    )
                )
                i = j
                continue

        if g.char in ("\u2013", "\u2014") and i + 1 < n and items[i + 1].glyph.char == "o":
            g2 = items[i + 1].glyph
            nxt = items[i + 2].glyph if i + 2 < n else None
            if g2.bbox.x0 - g.bbox.x1 <= 3.0 and (nxt is None or not nxt.char.islower()):
                g.mark(Disposition.COMBINED, "linear_multimap")
                g2.mark(Disposition.COMBINED, "linear_multimap")
                atoms.append(
                    _Atom(
                        kind="math",
                        x0=g.bbox.x0,
                        x1=g2.bbox.x1,
                        node=SymbolNode(r"\multimap", kind="relation", glyph_ids=[g.glyph_id, g2.glyph_id]),
                        glyphs=[g, g2],
                        force_math=True,
                    )
                )
                i += 2
                continue

        # Linear implication in mixed lines: 1-2 raised/underlined `_` followed by `o`
        if g.char == "_" and (lg.role == ScriptRole.SUP or g.underlined):
            j = i
            us_glyphs: list[Glyph] = []
            while j < n and items[j].glyph.char == "_" and (items[j].role == ScriptRole.SUP or items[j].glyph.underlined) and len(us_glyphs) < 3:
                us_glyphs.append(items[j].glyph)
                j += 1
            if us_glyphs and j < n and items[j].glyph.char == "o" and (items[j].glyph.bbox.x0 - us_glyphs[-1].bbox.x1 <= 4.0):
                all_mm = us_glyphs + [items[j].glyph]
                for x in all_mm:
                    x.mark(Disposition.COMBINED, "linear_multimap")
                atoms.append(
                    _Atom(
                        kind="math",
                        x0=all_mm[0].bbox.x0,
                        x1=all_mm[-1].bbox.x1,
                        node=SymbolNode(r"\multimap", kind="relation", glyph_ids=[x.glyph_id for x in all_mm]),
                        glyphs=all_mm,
                        force_math=True,
                    )
                )
                i = j + 1
                continue

        # Symbol font or MacRoman ring / dagger -> math token (plus any attached scripts!)
        if g.is_symbol or m.requires_math or lg.role != ScriptRole.MAIN:
            # Standalone raised `.` is `\cdot`
            if lg.role == ScriptRole.SUP and g.char == ".":
                g.mark(Disposition.EMITTED, "math_cdot")
                atoms.append(
                    _Atom(
                        kind="math",
                        x0=g.bbox.x0,
                        x1=g.bbox.x1,
                        node=SymbolNode(r"\cdot", kind="operator", glyph_ids=[g.glyph_id]),
                        glyphs=[g],
                        force_math=True,
                    )
                )
                i += 1
                continue
            scripts, j = _collect_trailing_scripts(items, i + 1)
            sub_slice = [lg] + scripts
            node = _build_math_sequence(sub_slice, profile)
            atoms.append(
                _Atom(
                    kind="math",
                    x0=sub_slice[0].glyph.bbox.x0,
                    x1=sub_slice[-1].glyph.bbox.x1,
                    node=node,
                    glyphs=[x.glyph for x in sub_slice],
                    force_math=True,
                    has_script=any(x.role != ScriptRole.MAIN for x in sub_slice),
                )
            )
            i = j
            continue

        # Ordinary word / number / alphanumeric run (same bold/italic/sans/underline)
        if g.char.isalnum():
            j = i
            run_lg: list[LineGlyph] = []
            while (
                j < n
                and items[j].role == ScriptRole.MAIN
                and not items[j].glyph.is_symbol
                and not map_glyph(items[j].glyph).requires_math
                and items[j].glyph.char.isalnum()
                and items[j].glyph.is_bold == g.is_bold
                and items[j].glyph.is_italic == g.is_italic
                and items[j].glyph.is_sans == g.is_sans
                and items[j].glyph.underlined == g.underlined
                and (not run_lg or items[j].glyph.bbox.x0 - run_lg[-1].glyph.bbox.x1 <= 2.5)
            ):
                run_lg.append(items[j])
                j += 1
            word = "".join(x.glyph.char for x in run_lg)
            # Attach English contractions/possessives (`'s`, `'t`, e.g., `CCC's`, `doesn't`, `Kleene's`, `60's`)
            # directly onto multi-char prose words/acronyms/numbers so `'s`/`'t` never splits into math!
            if (
                len(word) >= 2
                and not g.is_sans
                and j + 1 < n
                and items[j].role == ScriptRole.MAIN
                and items[j + 1].role == ScriptRole.MAIN
                and items[j].glyph.char in ("'", "\u2019")
                and items[j + 1].glyph.char in ("s", "t")
                and (j + 2 >= n or not items[j + 2].glyph.char.isalpha())
                and items[j].glyph.bbox.x0 - run_lg[-1].glyph.bbox.x1 <= 4.5
                and items[j + 1].glyph.bbox.x0 - items[j].glyph.bbox.x1 <= 2.5
                and (word.lower() not in _MATH_IDENTIFIERS)
            ):
                run_lg.append(items[j])
                run_lg.append(items[j + 1])
                word = word + "'" + items[j + 1].glyph.char
                j += 2
                atoms.append(
                    _Atom(
                        kind="word",
                        x0=run_lg[0].glyph.bbox.x0,
                        x1=run_lg[-1].glyph.bbox.x1,
                        text=word,
                        bold=g.is_bold,
                        italic=g.is_italic,
                        underlined=g.underlined,
                        glyphs=[x.glyph for x in run_lg],
                    )
                )
                i = j
                continue
            # Check for prime (`'` or `"` after 1-3 char identifier, e.g. `f'`, `g'`, `S'`, `in"`, `X"`) BEFORE trailing scripts
            # so `g'^{-1}` stays a single unified ScriptNode instead of `g'{}^{-1}`!
            prime_lg: list[LineGlyph] = []
            has_prime = False
            if (
                len(word) <= 3
                and j < n
                and items[j].role == ScriptRole.MAIN
                and items[j].glyph.char in ("'", "\u2019", '"')
                and (j + 1 >= n or not items[j + 1].glyph.char.isalpha())
                and (word not in _COMMON_SHORT_ENGLISH or word in ("in", "out"))
            ):
                prime_lg.append(items[j])
                j += 1
                has_prime = True
            scripts, j = _collect_trailing_scripts(items, j)
            all_scripts = prime_lg + scripts

            # Decide if forced math: scripts, prime, sans-serif constant, or underlined short identifier
            is_sans_const = g.is_sans and g.size <= 13.0 and word in profile.sans_serif_math_tokens
            is_ul_math = g.underlined and len(word) <= 4 and word.lower() not in ("if", "then", "else", "and", "or")
            if all_scripts or is_sans_const or is_ul_math:
                all_lg = run_lg + all_scripts
                node = _build_math_sequence(all_lg, profile)
                atoms.append(
                    _Atom(
                        kind="math",
                        x0=all_lg[0].glyph.bbox.x0,
                        x1=all_lg[-1].glyph.bbox.x1,
                        text=word,
                        node=node,
                        bold=g.is_bold,
                        italic=g.is_italic,
                        underlined=g.underlined,
                        glyphs=[x.glyph for x in all_lg],
                        force_math=True,
                        has_script=bool(all_scripts) or has_prime,
                    )
                )
            else:
                atoms.append(
                    _Atom(
                        kind="word",
                        x0=run_lg[0].glyph.bbox.x0,
                        x1=run_lg[-1].glyph.bbox.x1,
                        text=word,
                        bold=g.is_bold,
                        italic=g.is_italic,
                        underlined=g.underlined,
                        glyphs=[x.glyph for x in run_lg],
                    )
                )
            i = j
            continue

        # Punctuation / math operator char (`=`, `+`, `<`, `>`, `:`, `(`, `)`, `[`, `]`, `,`, `.`, `_`, `~`, etc.)
        scripts_p, j = _collect_trailing_scripts(items, i + 1)
        if scripts_p or g.char in ("=", "+", "<", ">", "~", "_", "\\"):
            all_lg = [lg] + scripts_p
            node = _build_math_sequence(all_lg, profile)
            atoms.append(
                _Atom(
                    kind="math",
                    x0=all_lg[0].glyph.bbox.x0,
                    x1=all_lg[-1].glyph.bbox.x1,
                    text=g.char,
                    node=node,
                    glyphs=[x.glyph for x in all_lg],
                    force_math=True,
                    has_script=bool(scripts_p),
                )
            )
        else:
            atoms.append(
                _Atom(
                    kind="punct",
                    x0=g.bbox.x0,
                    x1=g.bbox.x1,
                    text=g.char,
                    bold=g.is_bold,
                    italic=g.is_italic,
                    underlined=g.underlined,
                    glyphs=[g],
                )
            )
        i = j

    # Merge accidental mid-word bold/italic style splits inside touching lowercase English words
    # (e.g. Word 5.1 accidentally bolding `i` of `is`, or leaving `l` unbolded in `left`: `l`(roman)`eft`(bold))
    merged_atoms: list[_Atom] = []
    idx_m = 0
    while idx_m < len(atoms):
        a = atoms[idx_m]
        if (
            idx_m + 1 < len(atoms)
            and a.kind == "word"
            and atoms[idx_m + 1].kind == "word"
            and not a.force_math
            and not atoms[idx_m + 1].force_math
            and not a.has_script
            and not atoms[idx_m + 1].has_script
            and len(a.text) == 1
            and a.text.islower()
            and atoms[idx_m + 1].text.islower()
            and atoms[idx_m + 1].x0 - a.x1 <= 1.2
            and (
                (len(atoms[idx_m + 1].text) == 1 and (a.text + atoms[idx_m + 1].text) in _COMMON_SHORT_ENGLISH)
                or (len(atoms[idx_m + 1].text) >= 2 and a.bold != atoms[idx_m + 1].bold)
            )
        ):
            b = atoms[idx_m + 1]
            merged_atoms.append(
                _Atom(
                    kind="word",
                    x0=a.x0,
                    x1=b.x1,
                    text=a.text + b.text,
                    bold=b.bold if len(b.text) >= 2 else (a.bold and b.bold),
                    italic=a.italic or b.italic,
                    underlined=a.underlined and b.underlined,
                    glyphs=a.glyphs + b.glyphs,
                )
            )
            idx_m += 2
            continue
        merged_atoms.append(a)
        idx_m += 1
    atoms = merged_atoms

    # Insert virtual geometric spaces whenever Word 5.1 used a spaceless TD tab jump (gap >= 2.8pt)
    # between two adjacent non-space tokens so words never glue across tab stops.
    spaced: list[_Atom] = []
    for atom in atoms:
        if (
            spaced
            and spaced[-1].kind != "space"
            and atom.kind != "space"
            and atom.x0 - spaced[-1].x1 >= 2.8
        ):
            spaced.append(_Atom(kind="space", x0=spaced[-1].x1, x1=atom.x0, text=" ", glyphs=[]))
        spaced.append(atom)
    return spaced


def _is_math_candidate_word(atom: _Atom, prev_a: _Atom | None, next_a: _Atom | None, profile: BookProfile) -> bool:
    """Decide if a non-forced word atom should join an adjacent math expression."""
    w = atom.text
    if atom.force_math:
        return True
    if not w:
        return False

    # Bold category name like C, D, Set, EN when adjacent to math or brackets
    if atom.bold and w in profile.bold_category_tokens:
        if (prev_a and prev_a.force_math) or (next_a and next_a.force_math):
            return True
        if next_a and next_a.text in ("[", ":", "(", ","):
            return True
        if len(w) == 1 and w.isupper():
            # Single bold capital category variable (e.g., "a category C")
            return True

    # Single-letter math variable
    if len(w) == 1 and w.isalpha():
        if w in ("a", "A", "I"):
            _OP_REL_CHARS = set("=<>+-*/|" + "\u2192\u21d2\u2208\u2209\u2286\u2282\u2245\u2261\u2264\u2265\u2260\u00d7\u2297\u2295\u222a\u2229\u02da\u00b0\u22a2")
            if prev_a and prev_a.force_math:
                return True
            if next_a and next_a.force_math:
                # Guard against English indefinite article `"a"` / `"A"` before math-prefixed nouns like
                # `a \lambda-term`, `a \omega-chain`, `a T-algebra`, `a T_0 topology`, `A *-autonomous`!
                nxt_ch = next_a.glyphs[0].char if next_a.glyphs else (next_a.text[0] if next_a.text else "")
                is_nxt_op_rel = nxt_ch in _OP_REL_CHARS
                if w in ("a", "A") and not is_nxt_op_rel:
                    # If preceded by a prose word/clause-start (or None at start of sentence) and separated by space,
                    # treat `"a"` / `"A"` as the English article, NOT a math variable!
                    if (prev_a is None or prev_a.text.lower() in _BEFORE_ARTICLE_A or (prev_a.kind == "word" and len(prev_a.text) >= 3)) and (next_a.x0 - atom.x1 >= 1.5):
                        return False
                return True
            # Grammatical rule: the English article "a"/"A" NEVER precedes `,`, `.`, `;`, `:`, `)`, `]`, `}`,
            # nor words like `and`, `or`, `to`, `in`, `is`, `of`, `with`, `via`, etc.!
            if next_a and (
                next_a.text in (",", ".", ";", ":", ")", "]", "}", "'")
                or next_a.text.lower() in _NOT_AFTER_ARTICLE_A
            ):
                if w == "I" and next_a.text.lower() in ("is", "are", "have", "can", "will", "would"):
                    return False
                return True
            if prev_a and prev_a.text in ("(", "[", "{", ",") and (
                next_a is None or next_a.text in (",", ":", ")", "]", "}", "'") or len(next_a.text) <= 1
            ):
                return True
            return False
        # Any other single letter (b, c, d, f, g, h, m, n, p, q, r, s, t, x, y, z, B..Z)
        return True

    # Pure digits adjacent to math
    if w.isdigit():
        if (prev_a and prev_a.force_math) or (next_a and next_a.force_math):
            return True
        return False

    # Known short math identifiers (`id`, `dom`, `cod`, `fst`, `snd`, `eval`, `min`, `max`, `Ob`, `Mor`, etc.)
    if w in _MATH_IDENTIFIERS:
        if (prev_a and prev_a.force_math) or (next_a and next_a.force_math):
            return True
        if next_a and next_a.text in ("(", "[", "{", ":"):
            return True
        if (
            prev_a
            and prev_a.text in ("(", "[", ",")
            and next_a
            and (
                next_a.text in (")", "]", ",", "{", "[")
                or (
                    next_a.kind == "word"
                    and len(next_a.text) == 1
                    and next_a.text.isalpha()
                    and next_a.text not in ("a", "A", "I")
                )
            )
            and w not in ("ex", "swap", "push", "cons", "inc", "ins")
        ):
            return True

    return False


def parse_mixed_line(
    line: VisualLine,
    profile: BookProfile,
) -> tuple[list[TextSegment | InlineMathNode], bool]:
    """Parse a prose/mixed VisualLine into TextSegments and InlineMathNodes, returning (segments, has_qed)."""
    atoms = _tokenize_mixed_line(line, profile)
    has_qed = any(a.kind == "qed" for a in atoms)
    for a in atoms:
        if a.kind == "qed":
            for g in a.glyphs:
                g.mark(Disposition.EMITTED, "qed_marker")
    atoms = [a for a in atoms if a.kind != "qed"]
    if not atoms:
        return [], has_qed

    # Mark each non-space atom as math vs prose using local neighborhood propagation
    is_math = [a.force_math for a in atoms]

    def prev_nonspace(idx: int) -> _Atom | None:
        k = idx - 1
        while k >= 0 and atoms[k].kind == "space":
            k -= 1
        return atoms[k] if k >= 0 else None

    def next_nonspace(idx: int) -> _Atom | None:
        k = idx + 1
        while k < len(atoms) and atoms[k].kind == "space":
            k += 1
        return atoms[k] if k < len(atoms) else None

    # First pass: classify words
    for idx, a in enumerate(atoms):
        if a.kind == "word" and not is_math[idx]:
            pn = prev_nonspace(idx)
            nn = next_nonspace(idx)
            # Check wide math gap around single letter `a`
            if a.text in ("a", "A", "I"):
                left_gap = (a.x0 - atoms[idx - 1].x0) if idx > 0 and atoms[idx - 1].kind == "space" else 0.0
                right_gap = (atoms[idx + 1].x1 - a.x1) if idx + 1 < len(atoms) and atoms[idx + 1].kind == "space" else 0.0
                if left_gap >= 5.2 and right_gap >= 5.2 and a.text == "a":
                    # Only if preceded by typical math introducer like "object  a  in", "pair  a, b"
                    if pn and pn.text.lower() in ("object", "objects", "morphism", "element", "arrow", "set", "each", "all", "for", "of", "in"):
                        is_math[idx] = True
                        continue
            if _is_math_candidate_word(a, pn, nn, profile):
                is_math[idx] = True

    # Attach hom-set brackets `<Cat> [a, b]` (e.g. `C [0,0]`, `X [Ga, Gd_i]`, `PER [R,S]`) into the same math span
    for idx, a in enumerate(atoms):
        is_cat_head = (
            (is_math[idx] and a.bold)
            or (a.kind == "word" and a.text in profile.bold_category_tokens)
            or (a.kind == "word" and a.text in ("PER", "Set", "Cat", "Top", "Grp", "Pos", "EN", "ER"))
        )
        if not is_cat_head:
            continue
        n_idx = idx + 1
        while n_idx < len(atoms) and atoms[n_idx].kind == "space":
            n_idx += 1
        if n_idx >= len(atoms) or atoms[n_idx].text != "[":
            continue
        if atoms[n_idx].x0 - a.x1 > 10.0:
            continue
        # Find matching `]` within 14 atoms; ensure contents look like a hom-set (contains `,` and no long lowercase prose)
        depth = 0
        close_idx: int | None = None
        has_comma = False
        has_prose = False
        for k in range(n_idx, min(len(atoms), n_idx + 16)):
            tk = atoms[k].text
            if tk == "[":
                depth += 1
            elif tk == "]":
                depth -= 1
                if depth == 0:
                    close_idx = k
                    break
            elif tk == ",":
                has_comma = True
            elif atoms[k].kind == "word" and len(tk) >= 4 and tk.islower() and tk not in _MATH_IDENTIFIERS:
                has_prose = True
        if close_idx is not None and has_comma and not has_prose:
            is_math[idx] = True
            for k in range(idx + 1, close_idx + 1):
                is_math[k] = True

    # Attach matched `|...|` cardinality/discrete-category bars (e.g. `|X|`, `|Y^X|`, `|!X|`, `|a|`, `|\lambda|`),
    # `|=` satisfaction (`A |= \lambda\beta p`), and `[,]` pairing brackets (`[,]_0`) into math mode!
    bar_idxs = [idx for idx, a in enumerate(atoms) if a.text == "|"]
    for bi in range(0, len(bar_idxs) - 1):
        b0, b1 = bar_idxs[bi], bar_idxs[bi + 1]
        if b1 - b0 <= 10:
            inner_atoms = atoms[b0 + 1 : b1]
            has_long_prose = any(
                ia.kind == "word" and len(ia.text) >= 4 and ia.text.islower() and ia.text not in _MATH_IDENTIFIERS
                for ia in inner_atoms
            )
            if inner_atoms and not has_long_prose:
                is_math[b0] = True
                is_math[b1] = True
                for k in range(b0 + 1, b1):
                    if atoms[k].kind != "space" and (len(atoms[k].text) <= 2 or atoms[k].text in _MATH_IDENTIFIERS or atoms[k].kind == "punct"):
                        is_math[k] = True
    for idx, a in enumerate(atoms):
        # `|=` semantic satisfaction
        if a.text == "|" and idx + 1 < len(atoms) and atoms[idx + 1].text == "=":
            is_math[idx] = True
        # `[,]` or `[ , ]` when closing `]` is already math (e.g. `[,]_0`) or followed by `:` / `\to`
        if a.text == "[" and idx + 2 < len(atoms):
            # Look ahead skipping spaces for `,` then `]`
            k1 = idx + 1
            while k1 < len(atoms) and atoms[k1].kind == "space":
                k1 += 1
            if k1 < len(atoms) and atoms[k1].text == ",":
                k2 = k1 + 1
                while k2 < len(atoms) and atoms[k2].kind == "space":
                    k2 += 1
                if k2 < len(atoms) and atoms[k2].text == "]" and (is_math[k2] or (k2 + 1 < len(atoms) and atoms[k2 + 1].text == ":")):
                    for km in range(idx, k2 + 1):
                        is_math[km] = True

    # Second pass: attach math punctuation (`(`, `)`, `[`, `]`, `{`, `}`, `:`, `,`, `;`, `'`, `/`, `-`, `!`, `*`, `|`)
    # when adjacent to math atoms
    _MATH_PUNCT = set("()[]{}:,;'-/!*|")
    for _pass in range(2):
        for idx, a in enumerate(atoms):
            if a.kind == "punct" and a.text in _MATH_PUNCT:
                # Find indices of prev/next non-space
                p_idx = idx - 1
                while p_idx >= 0 and atoms[p_idx].kind == "space":
                    p_idx -= 1
                n_idx = idx + 1
                while n_idx < len(atoms) and atoms[n_idx].kind == "space":
                    n_idx += 1
                p_math = p_idx >= 0 and is_math[p_idx]
                n_math = n_idx < len(atoms) and is_math[n_idx]

                if a.text in ("(", "[", "{"):
                    if n_math:
                        is_math[idx] = True
                elif a.text in (")", "]", "}"):
                    if p_math:
                        is_math[idx] = True
                elif a.text in (":", ",", ";", "/", "-", "*", "|"):
                    if p_math and n_math:
                        is_math[idx] = True
                    elif a.text == "-" and n_math and p_idx >= 0 and atoms[p_idx].text in ("(", "[", ",", "="):
                        # Unary minus before a math atom inside parens/brackets (e.g. `g(-n)`)
                        is_math[idx] = True
                    elif a.text == ":" and p_math and n_idx < len(atoms) and atoms[n_idx].kind in ("word", "math"):
                        # e.g. `f: a -> b` where `f` is math and `:` immediately follows
                        if atoms[idx].x0 - atoms[p_idx].x1 <= 2.5 and n_math:
                            is_math[idx] = True
                elif a.text in ("'", "!"):
                    if p_math or n_math:
                        is_math[idx] = True

        # Re-check single-letter `a`, `A`, `I` or digits now adjacent to newly marked math punctuation (e.g. `(a, b)`)
        for idx, a in enumerate(atoms):
            if a.kind == "word" and not is_math[idx] and (len(a.text) == 1 or a.text.isdigit() or a.text in _MATH_IDENTIFIERS):
                p_idx = idx - 1
                while p_idx >= 0 and atoms[p_idx].kind == "space":
                    p_idx -= 1
                n_idx = idx + 1
                while n_idx < len(atoms) and atoms[n_idx].kind == "space":
                    n_idx += 1
                if (p_idx >= 0 and is_math[p_idx]) and (n_idx < len(atoms) and is_math[n_idx]):
                    if a.text not in ("is", "in", "of", "to", "or", "if", "as", "by", "on", "be", "an", "at"):
                        is_math[idx] = True

    # Bridge space runs between two math atoms into the same math span (if gap isn't a huge tab gap),
    # EXCEPT when a non-operator math expression is followed by a space and a parenthetical math remark
    # like `of b (a<b)`, `of b (Ret_b)`, `P (P^op)`, or `g∘h=id (h'∘g'=id)`.
    _BRIDGE_ALLOW_PAREN_PREV = set(
        "=<>+-:,;([{"
        + "\u2192\u21d2\u2191\u2193\u2208\u2286\u2282\u2245\u2261\u2264\u2265\u2260\u00d7\u2297\u2295\u222a\u2229\u02da\u00b0\u2200\u2203\u22a2!\u00ac\u039b\u03bb"
    )
    _PAREN_REL_CHARS = set("=<>:" + "\u2192\u21d2\u2208\u2286\u2282\u2245\u2261\u2264\u2265\u2260")
    _AFTER_PAREN_MATH_OPS = set("=<>+-:," + "\u2192\u21d2\u2208\u2286\u2282\u2245\u2261\u2264\u2265\u2260\u00d7\u2297\u2295\u222a\u2229\u02da\u00b0")
    idx = 0
    while idx < len(atoms):
        if atoms[idx].kind == "space":
            j_sp = idx
            while j_sp < len(atoms) and atoms[j_sp].kind == "space":
                j_sp += 1
            if idx > 0 and j_sp < len(atoms) and is_math[idx - 1] and is_math[j_sp]:
                if atoms[j_sp].x0 - atoms[idx - 1].x1 <= 18.0:
                    block_paren_bridge = False
                    if atoms[j_sp].text == "(":
                        prev_a = atoms[idx - 1]
                        prev_last = prev_a.glyphs[-1].char if prev_a.glyphs else (prev_a.text[-1] if prev_a.text else "")
                        # Check if a quantifier (\forall / \exists) precedes within the current math span
                        in_quant = any(
                            any(gg.char in ("\u2200", "\u2203") for gg in atoms[q].glyphs)
                            for q in range(max(0, idx - 8), idx)
                            if is_math[q]
                        )
                        if prev_last not in _BRIDGE_ALLOW_PAREN_PREV and not in_quant:
                            depth_p = 0
                            has_rel = False
                            close_p: int | None = None
                            for k in range(j_sp, min(len(atoms), j_sp + 30)):
                                for gg in atoms[k].glyphs:
                                    if gg.char == "(":
                                        depth_p += 1
                                    elif gg.char == ")":
                                        depth_p -= 1
                                    elif gg.char in _PAREN_REL_CHARS:
                                        has_rel = True
                                if depth_p <= 0 and k >= j_sp:
                                    close_p = k
                                    break
                            if close_p is not None:
                                # Check what immediately follows the closing `)`
                                after_idx = close_p + 1
                                while after_idx < len(atoms) and atoms[after_idx].kind == "space":
                                    after_idx += 1
                                after_is_math_op = False
                                if after_idx < len(atoms) and is_math[after_idx]:
                                    aft_a = atoms[after_idx]
                                    aft_first = aft_a.glyphs[0].char if aft_a.glyphs else (aft_a.text[0] if aft_a.text else "")
                                    if aft_first in _AFTER_PAREN_MATH_OPS:
                                        after_is_math_op = True
                                if has_rel or not after_is_math_op:
                                    block_paren_bridge = True
                    if not block_paren_bridge:
                        for k in range(idx, j_sp):
                            is_math[k] = True
            idx = j_sp
        else:
            idx += 1

    # Ensure balanced parentheses/brackets/braces inside each math span!
    # If a math span starts with unbalanced `)` or ends with unbalanced `(`, push that punct back to prose.
    i = 0
    while i < len(atoms):
        if not is_math[i]:
            i += 1
            continue
        j = i
        while j < len(atoms) and is_math[j]:
            j += 1
        # Check balance of () and [] inside [i, j) across ALL glyphs in the math span
        # (including delimiters attached to scripts like `[<x>M]_{\xi}`)
        for open_c, close_c in (("(", ")"), ("[", "]")):
            bal = 0
            for k in range(i, j):
                for gg in atoms[k].glyphs:
                    if gg.char == open_c:
                        bal += 1
                    elif gg.char == close_c:
                        bal -= 1
            if bal > 0 and atoms[i].kind == "punct" and atoms[i].text == open_c:
                is_math[i] = False
            elif bal < 0 and atoms[j - 1].kind == "punct" and atoms[j - 1].text == close_c:
                is_math[j - 1] = False
        i = j

    # Convert contiguous runs into TextSegment or InlineMathNode
    segments: list[TextSegment | InlineMathNode] = []
    i = 0
    while i < len(atoms):
        if is_math[i]:
            j = i
            math_nodes: list[MathNode] = []
            q_state = 0
            q_depth = 0
            _Q_CHARS = ("\u2200", "\u2203")
            _Q_REL = ("\u2208", "\u2286", "\u2282", ":")
            _Q_DOM_CONT = (",", "\u00d7", "\u2297", "\u2295", "\u222a", "\u2229", "\u2192", "[", "'", "\u2019", ")", "]", "}", ".", ";", ":", "+", "-")
            _OP_NO_WIDE_GAP = set("=<>+-:,;([{" + "\u2192\u21d2\u2208\u2286\u2282\u2245\u2261\u2264\u2265\u2260\u00d7\u2297\u2295\u222a\u2229\u02da\u00b0\u2200\u2203\u22a2")
            while j < len(atoms) and is_math[j]:
                a = atoms[j]
                if a.kind == "space":
                    for g in a.glyphs:
                        g.mark(Disposition.EXCLUDED, "math_inline_space")
                    # Peek ahead past consecutive spaces to see if a quantifier block just ended or a wide clause gap exists
                    k_nxt = j + 1
                    while k_nxt < len(atoms) and is_math[k_nxt] and atoms[k_nxt].kind == "space":
                        k_nxt += 1
                    emitted_sp = False
                    if q_state in (2, 4) and q_depth == 0 and k_nxt < len(atoms) and is_math[k_nxt]:
                        nxt_a = atoms[k_nxt]
                        nxt_ch = nxt_a.glyphs[0].char if nxt_a.glyphs else (nxt_a.text[0] if nxt_a.text else "")
                        if q_state == 2 and nxt_ch not in _Q_REL and nxt_ch not in (",", "'", "\u2019", ".", ";", ")", "]", "}"):
                            math_nodes.append(SymbolNode(r"\,", kind="space"))
                            q_state = 0
                            emitted_sp = True
                        elif q_state == 4 and nxt_ch not in _Q_DOM_CONT:
                            math_nodes.append(SymbolNode(r"\,", kind="space"))
                            q_state = 0
                            emitted_sp = True
                    # Preserve wide multi-space clause breaks (>= 5.5pt) between two non-operator math expressions
                    # (e.g., `for every <x,y> in A×B  p_A(<x,y>) = x`, `for all x in X  f(x) <= g(x)`)
                    # with a visible `\enspace` (0.5em) rather than thin `\,` so adjacent formulas never appear glued.
                    if not emitted_sp and j > i and k_nxt < len(atoms) and is_math[k_nxt] and atoms[j - 1].kind != "space":
                        gap_w = atoms[k_nxt].x0 - atoms[j - 1].x1
                        prev_a = atoms[j - 1]
                        nxt_a = atoms[k_nxt]
                        prev_last = prev_a.glyphs[-1].char if prev_a.glyphs else (prev_a.text[-1] if prev_a.text else "")
                        nxt_first = nxt_a.glyphs[0].char if nxt_a.glyphs else (nxt_a.text[0] if nxt_a.text else "")
                        if gap_w >= 5.5 and prev_last not in _OP_NO_WIDE_GAP and nxt_first not in _OP_NO_WIDE_GAP and nxt_first not in ")]},.;:":
                            math_nodes.append(SymbolNode(r"\enspace ", kind="space"))
                else:
                    # Unshifted Symbol degree sign `°` (U+00B0 at main baseline, immediately attached to
                    # preceding operand with no space AND not directly followed by another operand) is unary
                    # lifting `a^{\circ}` (whereas composition `\circ` sits between two morphisms like `f^- ° f^+`).
                    k_after_deg = j + 1
                    while k_after_deg < len(atoms) and is_math[k_after_deg] and atoms[k_after_deg].kind == "space":
                        k_after_deg += 1
                    nxt_deg_ch = ""
                    if k_after_deg < len(atoms) and is_math[k_after_deg]:
                        na = atoms[k_after_deg]
                        nxt_deg_ch = na.glyphs[0].char if na.glyphs else (na.text[0] if na.text else "")
                    is_lifting_end = (
                        not nxt_deg_ch
                        or nxt_deg_ch in (",", ".", ";", ":", ")", "]", "}", "=", "\u2192", "(")
                    )
                    is_unary_lifting = (
                        len(a.glyphs) == 1
                        and a.glyphs[0].codepoint == 0x00B0
                        and abs(a.glyphs[0].baseline_y - line.baseline_y) <= 1.2
                        and bool(math_nodes)
                        and j > i
                        and atoms[j - 1].kind != "space"
                        and is_lifting_end
                    )
                    if is_unary_lifting:
                        sup_circ = SymbolNode(r"\circ", kind="operator", glyph_ids=[a.glyphs[0].glyph_id])
                        a.glyphs[0].mark(Disposition.EMITTED, "math_glyph")
                        prev_nd = math_nodes[-1]
                        if isinstance(prev_nd, ScriptNode) and prev_nd.sup is None:
                            prev_nd.sup = sup_circ
                        else:
                            math_nodes[-1] = ScriptNode(base=prev_nd, sup=sup_circ)
                    elif a.node is not None:
                        math_nodes.append(a.node)
                    else:
                        lgs = [LineGlyph(g, ScriptRole.MAIN, 0.0) for g in a.glyphs]
                        math_nodes.append(_build_math_sequence(lgs, profile))
                    # Advance quantifier-header state across all glyphs of non-space atom
                    ch0 = a.glyphs[0].char if a.glyphs else (a.text[0] if a.text else "")
                    if ch0 in _Q_CHARS:
                        q_state = 1
                        q_depth = 0
                    elif q_state > 0:
                        for gg in a.glyphs:
                            if gg.char in ("(", "[", "{"):
                                q_depth += 1
                            elif gg.char in (")", "]", "}"):
                                q_depth = max(0, q_depth - 1)
                        if q_depth == 0 and ch0 not in ("(", "[", "{", ")", "]", "}"):
                            if ch0 in _Q_REL and q_state in (1, 2):
                                q_state = 3
                            elif ch0 == "," and q_state == 2:
                                q_state = 1
                            elif ch0 in (".", ";") or (ch0 == "," and q_state == 4):
                                q_state = 0
                            elif q_state == 1:
                                q_state = 2
                            elif q_state == 3:
                                q_state = 4
                j += 1
            if math_nodes:
                expr = math_nodes[0] if len(math_nodes) == 1 else SequenceNode(math_nodes)
                segments.append(InlineMathNode(expr=expr))
            i = j
        else:
            a = atoms[i]
            if a.kind == "space":
                for g in a.glyphs:
                    g.mark(Disposition.EMITTED, "prose_space")
                segments.append(TextSegment(text=" ", glyph_ids=[g.glyph_id for g in a.glyphs]))
            else:
                for g in a.glyphs:
                    g.mark(Disposition.EMITTED, "prose_text")
                segments.append(
                    TextSegment(
                        text=a.text,
                        bold=a.bold,
                        italic=a.italic,
                        underlined=a.underlined,
                        glyph_ids=[g.glyph_id for g in a.glyphs],
                    )
                )
            i += 1

    # Merge adjacent TextSegments with identical styling
    merged: list[TextSegment | InlineMathNode] = []
    for seg in segments:
        if (
            isinstance(seg, TextSegment)
            and merged
            and isinstance(merged[-1], TextSegment)
            and (
                seg.text == " "
                or (
                    merged[-1].bold == seg.bold
                    and merged[-1].italic == seg.italic
                    and merged[-1].underlined == seg.underlined
                )
            )
        ):
            if seg.text == " " and merged[-1].text.endswith(" "):
                continue
            merged[-1] = TextSegment(
                text=merged[-1].text + seg.text,
                bold=merged[-1].bold,
                italic=merged[-1].italic,
                underlined=merged[-1].underlined,
                glyph_ids=merged[-1].glyph_ids + seg.glyph_ids,
            )
        else:
            merged.append(seg)

    return merged, has_qed
