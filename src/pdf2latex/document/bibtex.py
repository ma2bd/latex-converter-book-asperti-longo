"""Structural BibTeX (.bib) parser, serializer, and in-text citation linker.

Parses source-extracted bibliography entries into genuine BibTeX records
(`@article`, `@book`, `@inproceedings`, `@incollection`, `@techreport`, `@misc`)
without hardcoding book contents, and links unambiguous in-text author-year
citations (e.g. `MacLane (1971)`, `Barr and Wells (1985)`) to `\\citet{...}`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class BibRecord:
    key: str
    entry_type: str
    authors_bib: str
    surnames: list[str]
    year: str
    title: str
    venue: str = ""
    extra: str = ""
    pages: str = ""
    raw_fallback: str = ""
    source_page: int = 0


_YEAR_RE = re.compile(r"\[(\d{4}(?:[a-z]|/\d+)?)\]")
# Match quoted title without confusing LaTeX umlaut accent `\"` for a closing quote
_QUOTED_TITLE_RE = re.compile(r'(?:``|“|(?<!\\)"|\u201c)(.+?)(?:\'\'|”|(?<!\\)"|\u201d)')
_BOLD_RE = re.compile(r"\\textbf\{([^}]+)\}")
_PAGES_RE = re.compile(r"\(?(\d{1,4}\s*[-–—]+\s*\d{1,4})\)?")


def _clean_bib_value(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = s.strip(" ,.;:")
    return s


def _normalize_authors(author_str: str) -> tuple[str, list[str]]:
    """Convert `Barr M., Wells C.F.` -> (`Barr, M. and Wells, C. F.`, [`Barr`, `Wells`])."""
    cleaned = author_str.strip().rstrip(",;")
    parts = [p.strip() for p in re.split(r",\s*|\s+and\s+", cleaned) if p.strip()]
    authors: list[str] = []
    surnames: list[str] = []
    for p in parts:
        # Remove stray formatting
        p_plain = re.sub(r"\\text[a-z]+\{([^}]*)\}", r"\1", p).strip()
        if not p_plain:
            continue
        # Match `Surname Initials` e.g. `Asperti A.`, `Scott P.J.`, `de Bruijn N.G.`, `Mac Lane S.`
        m = re.match(
            r"^((?:(?:Mac|Mc|de|van|von|di|da|le|la|De|Van|Von|Di)\s+)?[A-Za-zÀ-ÖØ-öø-ÿ'\"\\{}\-]+)\s+([A-Z]\.?(?:\s*[A-Z]\.?)*)$",
            p_plain,
        )
        if m:
            sur = m.group(1).strip()
            init = m.group(2).strip()
            # Ensure initials end with a period (`T` -> `T.`, `S.V` -> `S.V.`)
            if init and not init.endswith("."):
                init += "."
            authors.append(f"{sur}, {init}")
            surnames.append(re.sub(r"[^A-Za-z]", "", sur))
        else:
            authors.append(p_plain)
            m_w = re.match(r"([A-Za-z]+)", p_plain)
            if m_w:
                surnames.append(m_w.group(1))
    if not authors:
        return "Anonymous", []
    return " and ".join(authors), surnames


def parse_bib_entry(key: str, latex_text: str, raw_text: str, page: int) -> BibRecord:
    """Deterministically parse a single source bibliography entry into a BibRecord."""
    # Merge consecutive `\textbf{...} \textbf{...}` fragments (caused by line wraps in bold titles/venues)
    latex_text = re.sub(r"\\textbf\{([^}]*)\}(\s+)\\textbf\{([^}]*)\}", r"\\textbf{\1\2\3}", latex_text)
    latex_text = re.sub(r"\\textbf\{([^}]*)\}(\s+)\\textbf\{([^}]*)\}", r"\\textbf{\1\2\3}", latex_text)
    m_yr = _YEAR_RE.search(latex_text)
    if not m_yr:
        return BibRecord(
            key=key,
            entry_type="misc",
            authors_bib="Anonymous",
            surnames=[],
            year="",
            title=_clean_bib_value(latex_text),
            raw_fallback=latex_text,
            source_page=page,
        )

    year = m_yr.group(1)
    before_yr = latex_text[: m_yr.start()].strip()
    after_yr = latex_text[m_yr.end() :].strip()

    authors_bib, surnames = _normalize_authors(before_yr)

    # Extract title: either quoted `"..."` (article/inproceedings/techreport) or leading `\textbf{...}` (book)
    title = ""
    rest = after_yr
    m_q = _QUOTED_TITLE_RE.search(after_yr)
    is_quoted = False
    if m_q and m_q.start() < 15:
        is_quoted = True
        title = _clean_bib_value(m_q.group(1))
        rest = after_yr[m_q.end() :].strip().lstrip(" ,.")
    else:
        m_b = _BOLD_RE.search(after_yr)
        if m_b and m_b.start() < 15:
            title = _clean_bib_value(m_b.group(1))
            rest = after_yr[m_b.end() :].strip().lstrip(" ,.")
        else:
            # Fallback: take up to first comma or period
            parts = re.split(r"[,.]", after_yr, maxsplit=1)
            title = _clean_bib_value(parts[0])
            rest = parts[1].strip() if len(parts) > 1 else ""

    # Extract venue (bold journal/conference/series in `rest`) and pages
    venue = ""
    m_vb = _BOLD_RE.search(rest)
    if m_vb:
        venue = _clean_bib_value(m_vb.group(1))

    pages = ""
    m_pg = _PAGES_RE.search(rest)
    if m_pg:
        pages = re.sub(r"\s*[-–—]+\s*", "--", m_pg.group(1))

    # Classify BibTeX entry type structurally
    rest_low = rest.lower()
    venue_low = venue.lower()
    if not is_quoted:
        entry_type = "book"
    elif any(k in rest_low or k in venue_low for k in ("proc.", "proceedings", "symp", "conf", "lics", "popl", "icalp", "mfps", "lncs", "workshop", "school")):
        entry_type = "inproceedings"
    elif any(k in rest_low for k in ("ed.)", "eds.)", "in ", "essays", "handbook")):
        entry_type = "incollection"
    elif any(k in rest_low for k in ("tech.", "report", "thesis", "phd", "ph.d", "memo", "note interne", "manuscript", "preprint", "dept.")):
        entry_type = "techreport"
    elif venue:
        entry_type = "article"
    else:
        entry_type = "misc"

    # Clean remainder for `note` / `publisher` / `journal` / `booktitle`
    rest_clean = re.sub(r"\\textbf\{([^}]*)\}", r"\1", rest)
    rest_clean = re.sub(r"\\textit\{([^}]*)\}", r"\1", rest_clean)
    rest_clean = _clean_bib_value(rest_clean)

    return BibRecord(
        key=key,
        entry_type=entry_type,
        authors_bib=authors_bib,
        surnames=surnames,
        year=year,
        title=title or _clean_bib_value(after_yr),
        venue=venue,
        extra=rest_clean,
        pages=pages,
        raw_fallback=latex_text,
        source_page=page,
    )


def _bib_escape_braces(val: str) -> str:
    """Ensure balanced unescaped braces and no trailing dangling backslash inside BibTeX fields."""
    depth = 0
    out: list[str] = []
    i = 0
    n = len(val)
    while i < n:
        ch = val[i]
        if ch == "\\" and i + 1 < n:
            nxt = val[i + 1]
            out.append(ch)
            out.append(nxt)
            i += 2
            continue
        if ch == "{":
            depth += 1
            out.append(ch)
        elif ch == "}":
            if depth > 0:
                depth -= 1
                out.append(ch)
        else:
            out.append(ch)
        i += 1
    res = "".join(out).rstrip("\\")
    if depth > 0:
        res += "}" * depth
    return res


def serialize_bibtex(records: list[BibRecord]) -> str:
    """Serialize BibRecords deterministically into a clean, valid `bibliography.bib` file."""
    chunks: list[str] = [
        "% Deterministic BibTeX database reconstructed from source bibliography",
        "",
    ]
    for rec in records:
        chunks.append(f"% Source PDF page {rec.source_page}")
        chunks.append(f"@{rec.entry_type}{{{rec.key},")
        chunks.append(f"  author = {{{_bib_escape_braces(rec.authors_bib)}}},")
        chunks.append(f"  title = {{{{{_bib_escape_braces(rec.title)}}}}},")
        if rec.year:
            # Strip trailing letter (`1975a` -> `1975`) only for pure numeric year if needed; BibTeX accepts `1975a`
            chunks.append(f"  year = {{{rec.year}}},")
        if rec.entry_type == "article" and rec.venue:
            chunks.append(f"  journal = {{{_bib_escape_braces(rec.venue)}}},")
            # Put remaining volume/issue info in note if non-empty
            rem = _clean_bib_value(rec.extra.replace(rec.venue, "", 1))
            if rec.pages:
                chunks.append(f"  pages = {{{rec.pages}}},")
                rem = _clean_bib_value(re.sub(r"\(?" + re.escape(rec.pages.replace("--", "-")) + r"\)?", "", rem))
            if rem:
                chunks.append(f"  note = {{{_bib_escape_braces(rem)}}},")
        elif rec.entry_type in ("inproceedings", "incollection"):
            bt = rec.venue or rec.extra
            if bt:
                chunks.append(f"  booktitle = {{{_bib_escape_braces(bt)}}},")
            if rec.pages:
                chunks.append(f"  pages = {{{rec.pages}}},")
            rem = _clean_bib_value(rec.extra.replace(bt, "", 1)) if bt else ""
            if rem and rem != bt:
                chunks.append(f"  note = {{{_bib_escape_braces(rem)}}},")
        elif rec.entry_type == "book":
            if rec.extra:
                chunks.append(f"  publisher = {{{_bib_escape_braces(rec.extra)}}},")
        elif rec.entry_type == "techreport":
            if rec.extra:
                chunks.append(f"  institution = {{{_bib_escape_braces(rec.extra)}}},")
        else:
            if rec.extra:
                chunks.append(f"  howpublished = {{{_bib_escape_braces(rec.extra)}}},")
        chunks.append("}")
        chunks.append("")
    return "\n".join(chunks)


def build_citation_index(records: list[BibRecord]) -> dict[tuple[str, str], str]:
    """Build deterministic `(lowercase_author_key, year) -> bib_key` lookup for unambiguous in-text citations.

    Exact `(author, rec.year)` matches take precedence over 4-digit fallback matches
    (`rec.year[:4]`), so a suffixed entry like `Arbib1975a` does not suppress an exact
    `Arbib1975` (`1975`) entry.
    """
    exact: dict[tuple[str, str], list[str]] = {}
    fallback: dict[tuple[str, str], list[str]] = {}
    for rec in records:
        if not rec.year or not rec.surnames:
            continue
        if len(rec.surnames) == 1:
            au_key = rec.surnames[0].lower()
        elif len(rec.surnames) == 2:
            au_key = f"{rec.surnames[0].lower()}+{rec.surnames[1].lower()}"
        else:
            continue
        exact.setdefault((au_key, rec.year), []).append(rec.key)
        yr4 = rec.year[:4]
        if rec.year != yr4:
            fallback.setdefault((au_key, yr4), []).append(rec.key)

    # Exact unique matches always win; 4-digit fallbacks apply only when no exact match exists
    # for that 4-digit year and the fallback is itself unique.
    index: dict[tuple[str, str], str] = {k: v[0] for k, v in exact.items() if len(v) == 1}
    for k, v in fallback.items():
        if k not in exact and len(v) == 1:
            index[k] = v[0]
    return index


_CITE_TWO_RE = re.compile(
    r"\b([A-Z][A-Za-z'-]{2,})\s*(?:and|,|\\&)\s*([A-Z][A-Za-z'-]{2,})\s*\((\d{4}[a-z]?)\)"
)
_CITE_ONE_RE = re.compile(
    r"\b((?:Mac\s+)?[A-Z][A-Za-z'-]{2,})\s*\((\d{4}[a-z]?)\)"
)


def link_in_text_citations(lines: list[str], cite_index: dict[tuple[str, str], str]) -> list[str]:
    """Replace unambiguous `Author (YYYY)` and `Author1 and Author2 (YYYY)` references with `\\citet{key}`."""
    if not cite_index:
        return lines
    out: list[str] = []
    for ln in lines:
        if ln.startswith("%") or ln.startswith("\\chapter") or ln.startswith("\\section") or ln.startswith("\\subsection"):
            out.append(ln)
            continue

        def repl_two(m: re.Match[str]) -> str:
            a1, a2, yr = m.group(1), m.group(2), m.group(3)
            k = (f"{re.sub(r'[^a-z]', '', a1.lower())}+{re.sub(r'[^a-z]', '', a2.lower())}", yr)
            key = cite_index.get(k)
            return f"\\citet{{{key}}}" if key else m.group(0)

        def repl_one(m: re.Match[str]) -> str:
            a1, yr = m.group(1), m.group(2)
            k = (re.sub(r"[^a-z]", "", a1.lower()), yr)
            key = cite_index.get(k)
            return f"\\citet{{{key}}}" if key else m.group(0)

        s = _CITE_TWO_RE.sub(repl_two, ln)
        s = _CITE_ONE_RE.sub(repl_one, s)
        out.append(s)
    return out
