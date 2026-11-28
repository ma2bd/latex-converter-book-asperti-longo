"""Idiomatic LaTeX stylistic & semantic transformations (`--style idiomatic`).

Transforms structurally reconstructed LaTeX into publication-grade idiomatic LaTeX:
  - Title Case chapter and section headings (preserving acronyms & math)
  - Semantic category/operator macros (`\\cat{C}`, `\\id`, `\\dom`, `\\cod`, `\\Ob`, `\\Mor`, `\\eval`, etc.)
  - Proper AMS morphism typing `\\colon` and big operators `\\bigcup` / `\\bigcap`
  - Aligned multi-line derivations (`align*` on `&=`, `&\\cong`, `&\\equiv`, `&\\le`)
  - Semantic `\\defined{...}` (emphasis + automatic `\\index{...}`) for bold defined terms inside definitions
  - `cleveref` (`\\cref{...}`) cross-references and clean Latin abbreviation macros (`\\ie`, `\\eg`, `\\cf`)
"""

from __future__ import annotations

import re

_SMALL_TITLE_WORDS = {
    "a", "an", "and", "as", "at", "by", "for", "from", "in", "into", "of",
    "on", "or", "out", "over", "the", "to", "toward", "under", "up", "via", "with",
}

_PRESERVE_ACRONYMS = {
    "CCC", "CCCs", "CCC's", "PER", "PERs", "PL", "CAM", "EN", "ER", "CPO", "CPOs",
    "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
}

_CAT_MACRO_NAMES = {
    "C", "D", "E", "K", "Set", "Cat", "Top", "Grp", "Rel", "EN", "PER", "Petri",
    "pC", "pSet", "pPo", "pCPO", "pEN", "ER", "Graph", "CoMon", "pcD", "ED",
    "Dom", "Alg", "Mon", "Pos", "CPO", "Coh", "Pfn", "Fam", "Mod", "Pre", "Sh",
    "Stab", "Lin", "cMon", "CD", "PO", "Vect",
}

_MATH_OPERATOR_MACROS = {
    "Ob": r"\Ob",
    "Mor": r"\Mor",
    "id": r"\id",
    "dom": r"\dom",
    "cod": r"\cod",
    "eval": r"\eval",
    "fst": r"\fst",
    "snd": r"\snd",
    "cur": r"\cur",
    "app": r"\app",
    "proj": r"\proj",
    "nf": r"\nf",
    "FV": r"\FV",
    "Hom": r"\Hom",
    "Nat": r"\Nat",
    "Funct": r"\Funct",
    "min": r"\min",
    "max": r"\max",
    "sup": r"\sup",
    "inf": r"\inf",
}


def to_title_case(heading: str) -> str:
    """Convert ALL-CAPS or inconsistent-case chapter/section titles to proper English Title Case,
    preserving inline `$math$` spans, LaTeX control sequences (`\\textbf`, `\\emph`, etc.),
    and technical acronyms (`CCC`, `PER`, `PL`, etc.)."""
    # Split preserving `$...$` spans and LaTeX commands (`\textbf`, `\emph`, etc.) intact
    parts = re.split(r"(\$[^$]+\$|\\[A-Za-z]+)", heading)
    out_parts: list[str] = []
    word_idx = 0
    for part in parts:
        if not part:
            continue
        if (part.startswith("$") and part.endswith("$")) or part.startswith("\\"):
            out_parts.append(part)
            if part.startswith("$"):
                word_idx += 1
            continue
        tokens = re.split(r"(\s+)", part)
        rebuilt: list[str] = []
        after_colon = False
        for tok in tokens:
            if not tok or tok.isspace():
                rebuilt.append(tok)
                continue
            # Preserve hyphenated parts individually (e.g. `TYPE-FREE` -> `Type-Free`, `PL-CATEGORIES` -> `PL-Categories`)
            sub_words = tok.split("-")
            cased_subs: list[str] = []
            for si, sw in enumerate(sub_words):
                core_m = re.match(r"^([^A-Za-z]*)([A-Za-z']+)(.*)$", sw)
                if not core_m:
                    cased_subs.append(sw)
                    continue
                pre, word, post = core_m.group(1), core_m.group(2), core_m.group(3)
                # Preserve explicit acronyms
                if word in _PRESERVE_ACRONYMS:
                    cased_subs.append(sw)
                elif word.upper() in _PRESERVE_ACRONYMS and len(word) <= 4 and word.upper() not in ("IN", "OR", "AS", "AT", "TO", "OF", "ON", "UP", "BY", "AN"):
                    cased_subs.append(pre + word.upper() + post)
                elif word_idx > 0 and si == 0 and not after_colon and word.lower() in _SMALL_TITLE_WORDS:
                    cased_subs.append(pre + word.lower() + post)
                else:
                    # Handle `CCC's` -> `CCC's`, otherwise capitalize first letter
                    if word.lower().endswith("'s") and word[:-2].upper() in _PRESERVE_ACRONYMS:
                        cased_subs.append(pre + word[:-2].upper() + "'s" + post)
                    else:
                        cased_subs.append(pre + word[0].upper() + word[1:].lower() + post)
            res_tok = "-".join(cased_subs)
            after_colon = res_tok.endswith(":")
            rebuilt.append(res_tok)
            word_idx += 1
        out_parts.append("".join(rebuilt))
    return "".join(out_parts).strip()


def _rewrite_set_comprehensions(expr: str) -> str:
    """Convert set-comprehension `/` and `|` separators inside `\\{ ... \\}` to `\\mid`,
    while preserving quotients (`X/R`) and substitutions (`[N/x]`)."""
    if r"\{" not in expr or ("/" not in expr and "|" not in expr):
        return expr

    _PRED_TOKENS = (r"\in", r"\exists", r"\forall", "=", r"\le", r"\ge", "<", ">", r"\subseteq", r"\subset", r"\to", r"\vdash", r"\mid", ",", "(")
    out: list[str] = []
    i = 0
    n = len(expr)
    while i < n:
        if expr.startswith(r"\{", i):
            # Scan to matching `\}` (or end of expr if set comprehension spans into prose)
            set_depth = 1
            group_depth = 0  # (), [], {}
            j = i + 2
            cand_pos: int | None = None
            cand_ch: str = ""
            while j < n and set_depth > 0:
                if expr.startswith(r"\{", j):
                    set_depth += 1
                    j += 2
                    continue
                if expr.startswith(r"\}", j):
                    set_depth -= 1
                    if set_depth == 0:
                        break
                    j += 2
                    continue
                ch = expr[j]
                if ch == "\\" and j + 1 < n:
                    j += 2
                    continue
                if ch in ("(", "[", "{"):
                    group_depth += 1
                elif ch in (")", "]", "}"):
                    group_depth = max(0, group_depth - 1)
                elif set_depth == 1 and group_depth == 0 and cand_pos is None:
                    if ch == "|" and (j + 1 >= n or expr[j + 1] != "|"):
                        cand_pos = j
                        cand_ch = "|"
                    elif ch == "/":
                        cand_pos = j
                        cand_ch = "/"
                j += 1

            end_idx = j + 2 if (j < n and expr.startswith(r"\}", j)) else j
            inner_lhs = expr[i + 2 : cand_pos] if cand_pos is not None else ""
            inner_rhs = expr[cand_pos + 1 : j] if cand_pos is not None else ""

            should_replace = False
            if cand_pos is not None:
                if cand_ch == "|":
                    should_replace = True
                elif cand_ch == "/":
                    has_pred_rhs = any(tok in inner_rhs for tok in _PRED_TOKENS)
                    has_set_lhs = any(tok in inner_lhs for tok in (r"\in", r"\rangle", ")"))
                    if has_pred_rhs or (has_set_lhs and len(inner_rhs.strip()) >= 2):
                        should_replace = True

            if should_replace and cand_pos is not None:
                lhs_clean = expr[i:cand_pos].rstrip()
                rhs_clean = expr[cand_pos + 1 : end_idx].lstrip()
                out.append(lhs_clean + r" \mid " + rhs_clean)
            else:
                out.append(expr[i:end_idx])
            i = end_idx
            continue
        out.append(expr[i])
        i += 1
    return "".join(out)


def _idiomatic_math_expr(expr: str) -> str:
    """Rewrite a LaTeX math expression to use semantic macros, `\\colon`, `\\mid`, and `\\bigcup`/`\\bigcap`."""
    # Preserve any trailing `\tag{...}` (with optional `\\` line break) intact so symbols inside
    # the tag (e.g. `\tag{$\to\beta$}`) do not interfere with `\colon` detection on the equation body.
    tag_suffix = ""
    m_tag = re.search(r"(\s*\\tag\{(?:[^{}]|\{[^{}]*\})*\}(?:\s*\\\\)?\s*)$", expr)
    if m_tag:
        tag_suffix = m_tag.group(1)
        expr = expr[: m_tag.start()]

    # 1. `\mathbf{C}` / `\mathbf{Set}` -> `\cat{C}` / `\cat{Set}` for known category names
    def repl_cat(m: re.Match[str]) -> str:
        name = m.group(1)
        if name in _CAT_MACRO_NAMES:
            return f"\\cat{{{name}}}"
        return m.group(0)

    # 1. `\mathbf{CxC}` -> `\cat{C}\times\cat{C}`, and `\mathbf{C}` / `\mathbf{Set}` -> `\cat{C}` / `\cat{Set}`
    s = re.sub(r"\\mathbf\{([CD])x([CD])\}", lambda m: f"\\cat{{{m.group(1)}}}\\times\\cat{{{m.group(2)}}}", expr)
    s = re.sub(r"\\mathbf\{x([CD])\}", lambda m: f"\\times\\cat{{{m.group(1)}}}", s)
    s = re.sub(r"\\mathbf\{([A-Za-z]+)\}", repl_cat, s)
    s = re.sub(r"\\cat\{([A-Z])\}x\\cat\{([A-Z])\}", lambda m: f"\\cat{{{m.group(1)}}}\\times\\cat{{{m.group(2)}}}", s)
    s = re.sub(r"(?<![A-Za-z\\])([0tXYU])x([0ZYXU])(?![A-Za-z])", r"\1\\times \2", s)
    s = re.sub(r"\)x([A-Z0])(?![A-Za-z])", r")\\times \1", s)

    # 2. `\mathrm{id}` -> `\id`, `\mathrm{dom}` -> `\dom`, etc.
    def repl_op(m: re.Match[str]) -> str:
        name = m.group(1)
        macro = _MATH_OPERATOR_MACROS.get(name)
        if macro:
            nxt_is_alpha = m.end() < len(s) and s[m.end()].isalpha()
            return macro + (" " if nxt_is_alpha else "")
        return m.group(0)

    s = re.sub(r"\\mathrm\{([A-Za-z]+)\}", repl_op, s)

    # 3. `\cup_{...}` -> `\bigcup_{...}` and `\cap_{...}` -> `\bigcap_{...}`
    s = re.sub(r"\\cup(?=_\{)", r"\\bigcup", s)
    s = re.sub(r"\\cap(?=_\{)", r"\\bigcap", s)

    # 4. Prefix Linear Logic bang `!` before an operand (`!A`, `!\fst`, `!(A\cap B)`) -> `\mathord{!}`
    # so TeX does not treat `!` as `\mathclose` and strip binary spacing from preceding `\circ` / `\otimes`
    s = re.sub(r"(?<!\\mathord\{)!(?=[A-Za-z\\(])", lambda _: r"\mathord{!}", s)

    # 4b. Unary prefix `\setminus g(n)` (source Word 5.1 `\g(n)` shorthand for inverse/negated map) -> `\bar{g}(n)`
    s = re.sub(r"(?:^|(?<=[=,(\s]))\\setminus\s*([a-z])(?=\()", r"\\bar{\1}", s)

    # 4c. Semantic satisfaction `|=` -> `\models` ONLY when the `|` does NOT close an earlier unmatched `|`
    # (so `|a| =`, `|X\times Y| =`, `|!X| =`, `|\lambda| =` stay `| =`, while `TS_A |= M = N` -> `\models `)
    def _repl_models(m: re.Match[str]) -> str:
        prefix = s[: m.start()]
        # Count unescaped `|` characters before this `|=`
        bar_cnt = len(re.findall(r"(?<!\\)\|", prefix))
        if bar_cnt % 2 == 1:
            return "| = "
        return r"\models "

    s = re.sub(r"(?<!\\)\|=\s*", _repl_models, s)

    # 4d. Ensure separation before inline justification `\text{by ...}` / `\text{as ...}` in display equations
    s = re.sub(r"(?<!\\qquad )(?<!\\quad )(?<=[^\s{])\\text\{\s*(by|as|since|where)\b", r" \\qquad \\text{\1", s)
    # 4e. Latin abbreviations accidentally left in math mode (`i.e.`, `i. e.`, `e.g.`, `e. g.`) -> `\ie{}` / `\eg{}`
    s = re.sub(r"\bi\.\s*e\.", r"\\ie{}", s)
    s = re.sub(r"\be\.\s*g\.", r"\\eg{}", s)

    # 5. Set comprehensions `\{ x / P(x) \}` and `\{ x | P(x) \}` -> `\{ x \mid P(x) \}`
    s = _rewrite_set_comprehensions(s)

    # 6. Morphism typing colon `f:a\to b` -> `f \colon a \to b`
    # Apply only when `:` is NOT part of `:=` and is followed later in the same expression by `\to`
    if r"\to" in s and ":=" not in s:
        s = re.sub(r"(?<!:):(?!\s*=)(?=[^,;\]]*\\to\b)", lambda _: r" \colon ", s)
        s = re.sub(r"  +", " ", s)

    return s + tag_suffix


def _sanitize_index_key(term: str) -> str:
    """Build a safe `makeindex` key without special characters (`!`, `@`, `|`, `"`, `$`, `\\`)."""
    plain = re.sub(r"\$[^$]*\$", "", term)
    plain = re.sub(r"\\[A-Za-z]+\{([^}]*)\}", r"\1", plain)
    plain = re.sub(r"\\[A-Za-z]+", "", plain)
    plain = re.sub(r'["!@|{}()\[\]]', "", plain)
    plain = re.sub(r"\s+", " ", plain).strip(" ,.;:-")
    return plain.lower()


_NON_TERM_BOLD_WORDS = {
    "not", "only", "never", "always", "every", "both", "same", "also", "very", "just",
    "more", "less", "most", "some", "such", "this", "that", "these", "those", "here",
    "there", "then", "well", "still", "even", "each", "note", "proof", "hint", "example",
    "remark", "case", "step", "part", "fact", "out", "in", "on", "of", "to", "for",
    "and", "or", "if", "iff", "true", "false", "before", "after",
}


def _promote_defined_terms(line: str, *, strict_prose: bool = False) -> str:
    """Convert bold defined phrases (`\\textbf{pullback}`, `\\textbf{admissible family}`) into
    `\\defined{...}\\index{...}` (typeset with `\\emph` and indexed).

    When `strict_prose=True` (outside `definition` environments), skip uppercase category/header
    tokens, punctuation-terminated labels, and plain emphasis adverbs like `\\textbf{not}`.
    """
    def repl(m: re.Match[str]) -> str:
        inner = m.group(1).strip()
        # Normalize bold semantic interpretation brackets `\textbf{[ ]}` -> `$[\,]$` (never slanted `\emph{[ ]}`)
        if inner in ("[ ]", "[]"):
            return r"$[\,]$"
        # Preserve leading hyphen outside `\defined{...}` (e.g. `$\omega$\textbf{-complete}` -> `$\omega$-\defined{complete}`)
        lead_hyph = ""
        if inner.startswith("-"):
            lead_hyph = "-"
            inner = inner[1:].strip()
        # Skip non-alphabetic notation, single-letter names, math-only bold, or very long sentences
        if not inner or len(inner) < 3 or len(inner) > 45 or "$" in inner or "\\" in inner or not any(c.isalpha() for c in inner):
            return m.group(0)
        # Skip known category names like `\textbf{Set}`, `\textbf{Cat}`, `\textbf{EN}`, `\textbf{pPO}`
        if inner in _CAT_MACRO_NAMES or (len(inner) >= 2 and inner[0] == "p" and inner[1].isupper()):
            return f"{lead_hyph}$\\cat{{{inner}}}$" if inner in _CAT_MACRO_NAMES else m.group(0)
        if strict_prose:
            # Outside formal definitions, only promote lowercase defined terms (not headings, category
            # acronyms like `CPOS`/`FIL`, punctuation-ending labels like `out:`, or emphasis words like `not`)
            if not inner[0].islower() or inner[-1] in ".:;!?":
                return m.group(0)
            if len(inner) < 4 or inner.lower() in _NON_TERM_BOLD_WORDS:
                return m.group(0)
            if inner.isupper() or any(tok.isupper() and len(tok) >= 2 for tok in inner.split()):
                return m.group(0)
        idx_key = _sanitize_index_key(inner)
        if not idx_key or len(idx_key) < 3:
            return f"{lead_hyph}\\emph{{{inner}}}"
        return f"{lead_hyph}\\defined{{{inner}}}\\index{{{idx_key}}}"

    return re.sub(r"\\textbf\{([^}]+)\}", repl, line)


def _find_top_level_relation(line: str) -> int | None:
    """Return index of the first top-level (brace-depth 0) alignment relation in `line`, or None.
    Prefers `=`, `:=`, `\\cong`, `\\equiv`, `\\le`, `\\ge` over `\\Rightarrow` / `\\iff` when both occur."""
    primary_tokens = (":=", "=", r"\cong", r"\equiv", r"\le", r"\ge")
    secondary_tokens = (r"\Rightarrow", r"\iff")
    first_secondary: int | None = None
    depth = 0
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == "\\" and i + 1 < n:
            if depth == 0:
                for tok in primary_tokens:
                    if tok.startswith("\\") and line.startswith(tok, i):
                        end = i + len(tok)
                        if end == n or not line[end].isalpha():
                            return i
                if first_secondary is None:
                    for tok in secondary_tokens:
                        if line.startswith(tok, i):
                            end = i + len(tok)
                            if end == n or not line[end].isalpha():
                                first_secondary = i
                                break
            j = i + 1
            if line[j].isalpha():
                while j < n and line[j].isalpha():
                    j += 1
            else:
                j += 1
            i = j
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        elif depth == 0:
            if line.startswith(":=", i):
                return i
            if ch == "=" and (i == 0 or line[i - 1] not in ("<", ">", "!", ":")):
                return i
        i += 1
    return first_secondary


def _visible_math_len(s: str) -> int:
    """Approximate printed character length of a LaTeX math fragment (ignoring macro overhead)."""
    t = re.sub(r"\\tag\{(?:[^{}]|\{[^{}]*\})*\}", "", s)
    t = re.sub(r"\\text\{([^}]*)\}", r"\1", t)
    t = re.sub(r"\\(?:mathbf|mathrm|cat|mathsf|mathcal)\{([^}]*)\}", r"\1", t)
    t = re.sub(r"\\[A-Za-z]+", "X", t)
    t = re.sub(r"[{}^_ ]", "", t)
    return len(t)


def _is_justification_line(ln: str) -> bool:
    """True when a line inside a multi-line derivation is a prose justification (e.g. `\\text{by ...}`, `\\text{as ...}`)."""
    st = ln.strip()
    return bool(re.match(r"^\\text\{\s*(?:by|as|since|where|for|from|using|because)\b", st, re.IGNORECASE))


def _convert_gather_to_align(block_lines: list[str]) -> list[str]:
    """Convert a multi-line `gather*` derivation into a clean `align*` only when alignment improves readability."""
    raw_inner = block_lines[1:-1]
    if len(raw_inner) < 2 or any("&" in ln for ln in raw_inner):
        return block_lines

    # Drop degenerate standalone `=` rows (when source PDF placed `=` on its own line or repeated `=` across lines)
    inner: list[str] = []
    for ln in raw_inner:
        stripped = ln.rstrip("\\ ").strip()
        if stripped == "=":
            continue
        inner.append(ln)
    if len(inner) < 2:
        if len(inner) == 1:
            return [r"\[", inner[0].rstrip("\\ ").strip(), r"\]"]
        return block_lines
    # Also strip redundant trailing `=` on line k when line k+1 starts directly with `=`
    for k in range(len(inner) - 1):
        cur_no_brk = re.sub(r"\s*\\\\\s*$", "", inner[k]).rstrip()
        nxt_st = inner[k + 1].lstrip()
        if cur_no_brk.endswith("=") and nxt_st.startswith("="):
            trimmed = cur_no_brk[:-1].rstrip()
            if trimmed:
                inner[k] = trimmed + (r" \\" if inner[k].rstrip().endswith(r"\\") else "")

    positions: list[int | None] = []
    for ln in inner:
        if _is_justification_line(ln):
            positions.append(None)
        else:
            positions.append(_find_top_level_relation(ln))

    rel_count = sum(1 for p in positions if p is not None)
    if rel_count < 2:
        return block_lines

    # Check if this is a chained derivation (lines after line 0 start directly at a relation `=`, `\cong`, etc.)
    cont_lines = sum(1 for p in positions[1:] if p == 0)
    is_chained = cont_lines >= 1 and (rel_count >= len(inner) - 1 or cont_lines >= 2)

    if is_chained:
        lhs0_len = _visible_math_len(inner[0][: positions[0]]) if positions[0] is not None else 0
        max_rhs_len = max(
            (_visible_math_len(ln[p:]) for ln, p in zip(inner, positions) if p is not None),
            default=0,
        )
        aligned_inner: list[str] = []
        # Standard AMS pattern for long-LHS chained derivations: put `& LHS \\` on its own line so RHS stays centered
        if positions[0] is not None and positions[0] > 0 and lhs0_len >= 26 and max_rhs_len >= 42:
            lhs0 = inner[0][: positions[0]].rstrip()
            rhs0 = inner[0][positions[0] :]
            aligned_inner.append(f"& {lhs0} \\\\")
            aligned_inner.append(f"&{rhs0}")
            start_idx = 1
        else:
            start_idx = 0
        for ln, pos in zip(inner[start_idx:], positions[start_idx:]):
            if pos is not None:
                aligned_inner.append(ln[:pos] + "&" + ln[pos:])
            elif _is_justification_line(ln):
                aligned_inner.append(r"&\qquad " + ln.lstrip())
            else:
                aligned_inner.append("&" + ln)
        return [r"\begin{align*}"] + aligned_inner + [r"\end{align*}"]

    # Non-chained parallel equations: only align if almost all lines have a relation AND LHS lengths are balanced
    if rel_count < len(inner):
        return block_lines
    lhs_lens = [_visible_math_len(ln[:p]) for ln, p in zip(inner, positions) if p is not None]
    if not lhs_lens or max(lhs_lens) > 32 or (max(lhs_lens) - min(lhs_lens)) > 22:
        return block_lines

    aligned_inner = [ln[:pos] + "&" + ln[pos:] for ln, pos in zip(inner, positions) if pos is not None]
    return [r"\begin{align*}"] + aligned_inner + [r"\end{align*}"]


def idiomatic_transform_lines(lines: list[str]) -> list[str]:
    """Apply all deterministic idiomatic LaTeX upgrades to a chapter's LaTeX lines."""
    # Flatten any multi-line body entries so environment start/end delimiters are always on their own lines
    flat_lines: list[str] = []
    for entry in lines:
        flat_lines.extend(entry.split("\n"))
    lines = flat_lines

    out: list[str] = []
    in_definition = False
    in_display_math = False
    in_tikzcd = False
    in_tabular = False
    i = 0
    n = len(lines)

    while i < n:
        ln = lines[i]

        # Collect gather* blocks for align* promotion
        if ln.strip() == r"\begin{gather*}":
            j = i + 1
            while j < n and lines[j].strip() != r"\end{gather*}":
                j += 1
            if j < n:
                blk = [_idiomatic_math_expr(x) if idx > 0 and idx < (j - i) else x for idx, x in enumerate(lines[i : j + 1])]
                out.extend(_convert_gather_to_align(blk))
                i = j + 1
                continue

        if ln.startswith(r"\begin{definition}"):
            in_definition = True
            out.append(ln)
            i += 1
            continue
        if ln.startswith(r"\end{definition}"):
            in_definition = False
            out.append(ln)
            i += 1
            continue
        if ln.strip().startswith(r"\begin{tabular}"):
            in_tabular = True
            out.append(ln)
            i += 1
            continue
        if ln.strip() == r"\end{tabular}":
            in_tabular = False
            out.append(ln)
            i += 1
            continue
        if ln.strip().startswith(r"\begin{tikzcd}"):
            in_tikzcd = True
            out.append(ln)
            i += 1
            continue
        if ln.strip() == r"\end{tikzcd}":
            in_tikzcd = False
            out.append(ln)
            i += 1
            continue
        if ln.strip() == r"\[":
            in_display_math = True
            out.append(ln)
            i += 1
            continue
        if ln.strip() == r"\]":
            in_display_math = False
            out.append(ln)
            i += 1
            continue

        if ln.startswith("%") or ln.startswith(r"\label{"):
            out.append(ln)
            i += 1
            continue

        # Title Case headings (and remove stray space before hyphen after math symbol like `$\omega$ -Limits`)
        m_hdr = re.match(r"^(\\(?:chapter|section|subsection)\*?\{)(.*)(\})$", ln)
        if m_hdr:
            hdr_title = re.sub(r"(\$[^$]+\$)\s+-([A-Za-z])", r"\1-\2", to_title_case(m_hdr.group(2)))
            out.append(m_hdr.group(1) + hdr_title + m_hdr.group(3))
            i += 1
            continue

        # Pure display math / tikzcd lines -> semantic math macros
        if in_tikzcd:
            # In tikz-cd, apply semantic operator/category macros without inserting `\colon`
            s = re.sub(r"\\mathbf\{([A-Za-z]+)\}", lambda m: f"\\cat{{{m.group(1)}}}" if m.group(1) in _CAT_MACRO_NAMES else m.group(0), ln)
            s = re.sub(
                r"\\mathrm\{([A-Za-z]+)\}",
                lambda m: (
                    _MATH_OPERATOR_MACROS[m.group(1)] + (" " if m.end() < len(m.string) and m.string[m.end()].isalpha() else "")
                    if m.group(1) in _MATH_OPERATOR_MACROS
                    else m.group(0)
                ),
                s,
            )
            # In tikz-cd arrow labels (\scriptstyle), TeX suppresses \medmuskip around \circ; add explicit \, spacing
            if r"\arrow[" in s and r"\circ" in s:
                s = re.sub(r"(?<!\\,)\\circ(?!\\,)", lambda _: r"\,\circ\,", s)
            out.append(s)
            i += 1
            continue

        if in_display_math:
            # Wrap inference rule display lines in `mathpar` when standalone `\inferrule`
            if r"\inferrule" in ln and out and out[-1].strip() == r"\[" and i + 1 < n and lines[i + 1].strip() == r"\]":
                out[-1] = r"\begin{mathpar}"
                out.append(_idiomatic_math_expr(ln))
                out.append(r"\end{mathpar}")
                in_display_math = False
                i += 2
                continue
            out.append(_idiomatic_math_expr(ln))
            i += 1
            continue

        # Merge wrapped morphism typings like `$\tau_{a}$: $F(a)\to G(a)$` -> `$\tau_{a} \colon F(a)\to G(a)$`
        ln = re.sub(
            r"\$([^$\n]{1,40})\$\s*:\s*\$([^$\n]*\\to\b[^$\n]*)\$",
            lambda m: f"${m.group(1)} \\colon {m.group(2)}$",
            ln,
        )
        # Merge `$\cat{C}^{\mathbf{op}}$ \textbf{xC}$\to\cat{Set}$` -> `$\cat{C}^{\mathbf{op}}\times\cat{C}\to\cat{Set}$`
        ln = re.sub(
            r"\$([^$\n]+)\$\s*\\textbf\{x([CD])\}\$([^$\n]+)\$",
            lambda m: f"${m.group(1)}\\times\\cat{{{m.group(2)}}}{m.group(3)}$",
            ln,
        )
        # Mixed prose + inline math lines: split on `$...$` so prose transforms never touch math spans
        segs = re.split(r"(\$[^$\n]+\$)", ln)
        new_segs: list[str] = []
        for seg in segs:
            if seg.startswith("$") and seg.endswith("$") and len(seg) >= 2:
                new_segs.append("$" + _idiomatic_math_expr(seg[1:-1]) + "$")
            else:
                # Normalize ASCII product typos like `\textbf{CxC}`, `UxU`, `XxX` in prose before defined-term indexing
                p = re.sub(r"\\textbf\{([CD])x([CD])\}", lambda m: f"$\\cat{{{m.group(1)}}}\\times\\cat{{{m.group(2)}}}$", seg)
                p = re.sub(r"\b([CD])x([CD])\b", lambda m: f"$\\cat{{{m.group(1)}}}\\times\\cat{{{m.group(2)}}}$", p)
                p = re.sub(r"\b([UX])x\1\b", lambda m: f"${m.group(1)}\\times {m.group(1)}$", p)
                p = _promote_defined_terms(p, strict_prose=not in_definition) if not in_tabular else p
                p = re.sub(r"\\textbf\{\[\s*\]\}", lambda _: r"$[\,]$", p)
                p = re.sub(r"\bi\.\s*e\.", r"\\ie{}", p)
                p = re.sub(r"\be\.\s*g\.", r"\\eg{}", p)
                new_segs.append(p)
        # Insert non-breaking tie `~` between short prepositions (`in`, `of`, `to`, `on`, `over`, `from`, `by`, `at`, `as`, `for`)
        # and an immediately following short math symbol (e.g. `in $\cat{C}$` -> `in~$\cat{C}$`, `of $X$` -> `of~$X$`)
        _SHORT_MATH_RE = re.compile(
            r"^\$(?:\\cat\{[A-Za-z]+\}|\\mathbf\{[A-Za-z]+\}|[A-Za-z](?:_\{?[A-Za-z0-9']+\}?)?(?:\^\{?[A-Za-z0-9'*-]+\}?)?)\$$"
        )
        for idx_s in range(len(new_segs) - 1):
            if not new_segs[idx_s].startswith("$") and _SHORT_MATH_RE.match(new_segs[idx_s + 1]):
                new_segs[idx_s] = re.sub(
                    r"\b(in|of|to|on|over|from|by|at|as|for) $",
                    r"\1~",
                    new_segs[idx_s],
                )
        s = "".join(new_segs)

        out.append(s)
        i += 1

    return out
