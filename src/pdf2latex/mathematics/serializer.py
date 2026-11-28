"""Serialize structured mathematical AST nodes and mixed lines to clean, idiomatic LaTeX."""

from __future__ import annotations

import re

from pdf2latex.fonts import escape_latex_text
from pdf2latex.mathematics.ast import (
    DelimitedNode,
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


def _needs_space(prev: str, nxt: str) -> bool:
    if not prev or not nxt:
        return False
    # If prev ends with a LaTeX control sequence (\alpha, \to, \in, \circ) and nxt starts with ASCII letter
    m = re.search(r"\\[A-Za-z]+$", prev)
    if m and nxt[0].isalpha():
        return True
    return False


def serialize_math_node(node: MathNode) -> str:
    """Serialize a structured MathNode deterministically to LaTeX math code."""
    if isinstance(node, SymbolNode):
        return node.latex

    if isinstance(node, IdentifierNode):
        if node.style == "bf":
            return f"\\mathbf{{{node.name}}}"
        if node.style == "sf":
            return f"\\mathsf{{{node.name}}}"
        if node.style == "rm":
            return f"\\mathrm{{{node.name}}}"
        if node.style == "tt":
            return f"\\mathtt{{{node.name}}}"
        return node.name

    if isinstance(node, ScriptNode):
        base_s = serialize_math_node(node.base)
        if not base_s:
            base_s = "{}"
        # Avoid double-script TeX errors (`a^b^c`, `a'^c`, `a_{b}_{c}`);
        # note `f'_{i}` is valid TeX without braces, whereas `f'^{2}` needs `{f'}^{2}`!
        needs_wrap = (
            isinstance(node.base, ScriptNode)
            or (base_s.endswith("'") and node.sup is not None)
            or bool(re.search(r"[_^](\{[^{}]*\}|[A-Za-z0-9])$", base_s))
        )
        if needs_wrap:
            base_s = "{" + base_s + "}"
        out = base_s
        if node.sub is not None:
            sub_s = serialize_math_node(node.sub).strip()
            if sub_s:
                out += f"_{{{sub_s}}}"
        if node.sup is not None:
            sup_s = serialize_math_node(node.sup).strip()
            if sup_s:
                out += f"^{{{sup_s}}}"
        return out

    if isinstance(node, UnderlineNode):
        body_s = serialize_math_node(node.body).strip()
        return f"\\underline{{{body_s}}}"

    if isinstance(node, OverbraceNode):
        body_s = serialize_math_node(node.body).strip()
        if node.label is not None:
            lbl_s = serialize_math_node(node.label).strip()
            return f"\\overbrace{{{body_s}}}^{{{lbl_s}}}"
        return f"\\overbrace{{{body_s}}}"

    if isinstance(node, DelimitedNode):
        return f"{node.left}{serialize_math_node(node.body)}{node.right}"

    if isinstance(node, InferenceRuleNode):
        prem_parts = [serialize_math_node(p).strip() for p in node.premises]
        prem_s = r" \qquad ".join(p for p in prem_parts if p)
        conc_s = serialize_math_node(node.conclusion).strip()
        name_opt = f"[{node.name}]" if node.name else ""
        res = f"\\inferrule{name_opt}{{{prem_s}}}{{{conc_s}}}"
        if node.side_condition:
            res += f" \\quad \\text{{{node.side_condition}}}"
        return res

    if isinstance(node, SequenceNode):
        parts: list[str] = []
        for item in node.items:
            s = serialize_math_node(item)
            if not s:
                continue
            if parts and _needs_space(parts[-1], s):
                parts.append(" ")
            parts.append(s)
        raw = "".join(parts)
        # Clean pair angle brackets `<a, b>` -> `\langle a, b \rangle` when balanced and containing comma
        raw = _normalize_angle_pairs(raw)
        return raw

    return ""


def _normalize_angle_pairs(s: str) -> str:
    """Convert pairing angle brackets `<expr1, expr2>` (including nested pairs and `<,>`) to `\\langle ... \\rangle` conservatively."""
    def repl(m: re.Match[str]) -> str:
        inner = m.group(1)
        if "," in inner and "<" not in inner and ">" not in inner and len(inner) <= 180:
            # Guard against inequalities like `a < b, c > d` (top-level relational operators outside parens/brackets)
            depth = 0
            has_top_rel = False
            for idx, ch in enumerate(inner):
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    depth = max(0, depth - 1)
                elif depth == 0 and ch == "=" and (idx == 0 or inner[idx - 1] not in (":", "!")):
                    has_top_rel = True
                    break
            if has_top_rel:
                return m.group(0)
            inner_s = inner.strip()
            if inner_s == ",":
                return r"\langle,\rangle "
            return r"\langle " + inner_s + r"\rangle "
        return m.group(0)

    out = s
    for _ in range(4):
        nxt = re.sub(r"<([^<>]{1,180})>", repl, out)
        if nxt == out:
            break
        out = nxt
    return out


def serialize_mixed_segments(
    segments: list[TextSegment | InlineMathNode],
    *,
    default_italic: bool = False,
) -> str:
    """Serialize a sequence of prose TextSegments and InlineMathNodes into clean, typographically sound LaTeX."""
    out: list[str] = []
    for seg in segments:
        if isinstance(seg, InlineMathNode):
            math_s = serialize_math_node(seg.expr).strip()
            if not math_s:
                continue
            # Ensure space before `$math$` if preceding text ended with an alphanumeric word or closing paren
            if out and out[-1] and (out[-1][-1].isalnum() or out[-1][-1] in (")", "]")):
                out.append(" ")
            out.append(f"${math_s}$")
        else:
            raw = seg.text
            if not raw:
                continue
            lead_sp = " " if raw[0].isspace() else ""
            trail_sp = " " if len(raw) > 1 and raw[-1].isspace() else ""
            core = raw.strip()
            if not core:
                if not out or not out[-1].endswith(" "):
                    out.append(" ")
                continue
            # Normalize spaced ASCII ellipsis `. . .` -> `\dots`
            core_norm = re.sub(r"\.\s+\.\s+\.", "\u2026", core)
            esc = escape_latex_text(core_norm)
            # Never wrap pure punctuation (`,`, `.`, `;`, `:`) in `\textbf{...}` or `\textit{...}`
            is_pure_punct = all(ch in ",.;:()[]{}-'\"`" for ch in core)
            if not is_pure_punct:
                if seg.underlined:
                    esc = f"\\underline{{{esc}}}"
                if seg.bold and seg.italic and not default_italic:
                    esc = f"\\textbf{{\\textit{{{esc}}}}}"
                elif seg.bold:
                    esc = f"\\textbf{{{esc}}}"
                elif seg.italic and not default_italic:
                    esc = f"\\textit{{{esc}}}"
            # Ensure space after `$math$` if this text starts with a word or `(` (not punctuation/hyphen-suffix)
            if (
                not lead_sp
                and out
                and out[-1].endswith("$")
                and core[0] not in (",", ".", ";", ":", ")", "]", "}", "-", "'", "\u2019", '"', "\u201d", "?", "!")
            ):
                lead_sp = " "
            out.append(lead_sp + esc + trail_sp)
    res = "".join(out)
    # Collapse redundant spaces and remove floating spaces before punctuation (`,`, `.`, `;`, `:`, `)`, `]`)
    res = re.sub(r"  +", " ", res)
    res = re.sub(r" +([,.;:!?])(?=\s|$|\)|\]|''|\"|})", r"\1", res)
    res = re.sub(r"\( +", "(", res)
    res = re.sub(r" +\)", ")", res)
    return res
