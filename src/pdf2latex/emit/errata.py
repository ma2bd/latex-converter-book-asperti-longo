"""Deterministic registry of verified errata in the original 1991 manuscript.

Every rule below was verified directly against ``inputs/book.pdf`` (Asperti & Longo,
*Categories, Types, and Structures*, MIT Press 1991). Each rule is strictly scoped to
its exact ``(chapter, source_pdf_page)`` band and wraps every editorial correction in
``\\erratum{...}`` (rendered in red via ``ErrataRed`` in ``macros.tex``) so readers can
immediately distinguish editorial fixes from the original 1991 text.

Enabled by default via ``--apply-errata`` (disable with ``--no-apply-errata`` to emit
the unamended 1991 manuscript text).
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ErratumRule:
    """Single verified, page-scoped editorial correction to the 1991 manuscript."""

    erratum_id: str
    chapter: int
    page: int  # 1-indexed source PDF page
    find: str
    replace: str
    note: str


# Verified errata rules across Chapters 1–12 (atomic formula/token pairs only).
ERRATA_RULES: tuple[ErratumRule, ...] = (
    # --- Chapter 1 ---
    ErratumRule(
        "1.1", 1, 12,
        "of~$B$ and $C$ induced by~$g$ and $g'$",
        r"of~$B$ and \erratum{$B'$} induced by~$g$ and $g'$",
        "g': B' -> A decomposes B', not C",
    ),
    ErratumRule(
        "1.2", 1, 13,
        "Prove that a split monic is an iso.",
        r"Prove that a split monic \erratum{which is epic} is an iso.",
        "Split monic alone need not be iso; requires epic",
    ),
    ErratumRule(
        "1.3", 1, 14,
        r"$k\in\cat{C}[a,b,]$",
        r"$k\in\cat{C}[\erratum{a,b}]$",
        "Remove stray trailing comma in hom-set C[a,b,]",
    ),
    ErratumRule(
        "1.4", 1, 14,
        r"Let $a<b$ via $(j,i)$.",
        r"Let $a<b$ via \erratum{$(i,j)$}.",
        "Order of retraction pair matches Def. 1.4.2(ii)",
    ),
    # --- Chapter 2 ---
    ErratumRule(
        "2.0", 2, 19,
        r"for every $\langle x,y\rangle$ in $A\times B\enspace p_{A}(\langle x,y\rangle)=x",
        r"for every $\langle x,y\rangle$ in $A\times B$\erratum{,} $p_{A}(\langle x,y\rangle)=x",
        "Missing comma between domain A x B and projection equation p_A(<x,y>) = x",
    ),
    ErratumRule(
        "2.1", 2, 21,
        r"\id_{a\times b}=\langle p_{a},p_{b}\rangle \circ\langle q_{a},q_{b}\rangle",
        r"\id_{a\times b}=\erratum{\langle q_{a},q_{b}\rangle \circ\langle p_{a},p_{b}\rangle}",
        "First composite was reversed relative to p. 20",
    ),
    ErratumRule(
        "2.2", 2, 23,
        r"morphisms from~$b$ to~$a$.",
        r"morphisms from~\erratum{$a$} to~\erratum{$b$}.",
        "b^a represents morphisms from a to b",
    ),
    ErratumRule(
        "2.3", 2, 27,
        r"(in_{a}\times\id_{c})+(in_{a}\times\id_{c})",
        r"(in_{a}\times\id_{c})+(\erratum{in_{b}}\times\id_{c})",
        "Second summand should be in_b x id_c",
    ),
    ErratumRule(
        "2.4", 2, 29,
        r"every finite element in~$X^{Y}$ has the form (*) and, in particular, $X^{Y}$ is a Scott domain.",
        r"every finite element in~\erratum{$Y^{X}$} has the form (*) and, in particular, \erratum{$Y^{X}$} is a Scott domain.",
        "Swapped X^Y back to Y^X",
    ),
    ErratumRule(
        "2.5", 2, 31,
        r"subsets of $P(|X|)$",
        r"\erratum{elements} of $P(|X|)$",
        "Points of X are elements of P(|X|), i.e., subsets of |X|",
    ),
    ErratumRule(
        "2.6", 2, 33,
        r"[mod $Y^{X}$]",
        r"[mod \erratum{$Y^{X}\times X$}]",
        "Pair consistency is mod Y^X x X",
    ),
    ErratumRule(
        "2.7", 2, 34,
        r"set of disjoint subsets of $\omega$",
        r"set of \erratum{pairs of} disjoint subsets of $\omega$",
        "T^omega consists of pairs of disjoint subsets of omega",
    ),
    ErratumRule(
        "2.8", 2, 35,
        r"f\circ h'=g\circ h'",
        r"f\circ \erratum{h}=g\circ \erratum{h}",
        "Remove stray prime on h",
    ),
    ErratumRule(
        "2.9", 2, 35,
        r"\id_{a}\circ i=i\circ\id_{a}",
        r"\id_{a}\circ i=i\circ\erratum{\id_{e}}",
        "Domain of i: e -> a is e, not a",
    ),
    ErratumRule(
        "2.10", 2, 35,
        r"h\circ i=\id_{a}",
        r"h\circ i=\erratum{\id_{e}}",
        "h o i is the identity on e, not a",
    ),
    ErratumRule(
        "2.11", 2, 36,
        r"p_{2}\circ\langle g,\id_{a}\rangle \circ\snd=p_{2}\circ\langle g\circ\snd,\snd\rangle",
        r"\erratum{p_{1}}\circ\langle g,\id_{a}\rangle \circ\snd=\erratum{p_{1}}\circ\langle g\circ\snd,\snd\rangle",
        "First projection p_1 extracts g o snd",
    ),
    ErratumRule(
        "2.12", 2, 38,
        r"$\exists k \colon d\to d',k$ iso, $m'=m\circ k,h'=h\circ k$.",
        r"$\exists k \colon \erratum{d'\to d},k$ iso, $m'=m\circ k,h'=h\circ k$.",
        "Direction of k must be d' -> d for m o k = m'",
    ),
    ErratumRule(
        "2.13", 2, 38,
        r"define $[n,k]\circ[m,h] \colon a\to b$",
        r"define $[n,k]\circ[m,h] \colon a\to \erratum{c}$",
        "Composite codomain is c, not b",
    ),
    ErratumRule(
        "2.14", 2, 41,
        r"\tau_{c}(f)=$ $h$",
        r"\tau_{c}(f)=\erratum{g.}$",
        "tau_c(f) = g, not h",
    ),
    ErratumRule(
        "2.15", 2, 41,
        r"in definition 2.6.4,",
        r"in \erratum{\cref{prop:2.6.4}},",
        "2.6.4 is a Proposition, not a Definition",
    ),
    # --- Chapter 3 ---
    ErratumRule(
        "3.1", 3, 52,
        r"or by ``$g\circ\_\circ h$.''",
        r"or by ``$\erratum{k}\circ\_\circ h$.''",
        "Matches C[h, k]",
    ),
    ErratumRule(
        "3.2", 3, 53,
        r"(contravariant) hom-functor",
        r"(\erratum{covariant}) hom-functor",
        "C[a,_] is covariant",
    ),
    ErratumRule(
        "3.3", 3, 55,
        r"&=G(f)\circ\tau_{a}^{-1}.",
        r"&=\erratum{F}(f)\circ\tau_{a}^{-1}.",
        "Naturality of tau^{-1} yields F(f) o tau_a^{-1}",
    ),
    ErratumRule(
        "3.4", 3, 56,
        r"in \cref{sec:2.5}",
        r"in \erratum{\cref{sec:2.6}}",
        "Lifting / pEN are in Section 2.6, not 2.5",
    ),
    ErratumRule(
        "3.5", 3, 57,
        r"K(\tau_{b})\circ K(F(f))=K(\tau_{b}\circ F(f))",
        r"K(\erratum{\tau_{b'}})\circ K(F(f))=K(\erratum{\tau_{b'}}\circ F(f))",
        "Restored dropped prime on b'",
    ),
    ErratumRule(
        "3.6", 3, 59,
        r"\Lambda_{c'}(f)\circ g=\Lambda_{c}(f\circ g\times\id),",
        r"\erratum{\Lambda_{c}}(f)\circ g=\erratum{\Lambda_{d}}(f\circ \erratum{(g\times\id)}),",
        "Subscripts match f: c x a -> b and g: d -> c",
    ),
    ErratumRule(
        "3.7", 3, 61,
        r"definitions 3.3.1 and 3.3.2",
        r"\erratum{propositions} 3.3.1 and 3.3.2",
        "3.3.1 and 3.3.2 are Propositions",
    ),
    ErratumRule(
        "3.8", 3, 64,
        r"implies $f(\Phi)\downarrow x$)",
        r"implies $f(\Phi)\downarrow \erratum{f(x)}$)",
        "Continuity sends Phi -> x to f(Phi) -> f(x)",
    ),
    ErratumRule(
        "3.9", 3, 66,
        r"see example 3.3.2)",
        r"see \erratum{\cref{ex:3.2.2}})",
        "Example 3.2.2, not 3.3.2",
    ),
    ErratumRule(
        "3.10", 3, 66,
        r"f\in\cat{C}[s,r]",
        r"f\in\cat{C}[\erratum{r,s}]",
        "Domain/codomain of f for f o g with g: d -> r",
    ),
    ErratumRule(
        "3.11", 3, 66,
        r"&=Y(g)_{c}(f\circ h) \\",
        r"&=Y(g)_{c}(\erratum{h\circ f}) \\",
        "Contravariant hom-functor precomposes: h o f",
    ),
    ErratumRule(
        "3.12", 3, 67,
        r"\pi_{1} \colon X\to F,\pi_{2} \colon X\to F",
        r"\pi_{1} \colon X\to F,\pi_{2} \colon X\to \erratum{G}",
        "Second projection lands in G, not F",
    ),
    ErratumRule(
        "3.13", 3, 68,
        r"h\in\cat{C}[c,d],n\in F(d)",
        r"h\in\cat{C}[c,d],n\in \erratum{F(c)}",
        "n must be in F(c) to apply F(h): F(c) -> F(d)",
    ),
    # --- Chapter 4 ---
    ErratumRule(
        "4.1", 4, 71,
        r"is a function $f \colon A\to A$",
        r"is a function $f \colon A\to \erratum{A'}$",
        "Homomorphism from A to A'",
    ),
    ErratumRule(
        "4.2", 4, 72,
        r"Then an $\omega$-algebra $(A,\alpha)$",
        r"Then an \erratum{$\Omega$}-algebra $(A,\alpha)$",
        "Signature is Omega, not omega",
    ),
    ErratumRule(
        "4.3", 4, 73,
        r"&=\id_{c} \qquad \text{since $T$ is a functor.}",
        r"&=\erratum{\id_{T(c)}} \qquad \text{since $T$ is a functor.}",
        "T(id_c) = id_{T(c)}",
    ),
    ErratumRule(
        "4.4", 4, 74,
        r"of objects over~$a$, or slice category,",
        r"of objects \erratum{under}~$a$, or \erratum{coslice} category,",
        "(K_a downarrow id_C) is objects under a (coslice)",
    ),
    ErratumRule(
        "4.5", 4, 77,
        r"\mu_{c}\circ\eta_{T(c)}=\id_{c}",
        r"\mu_{c}\circ\eta_{T(c)}=\erratum{\id_{T(c)}}",
        "Monad unit law on T(c) gives id_{T(c)}",
    ),
    ErratumRule(
        "4.6", 4, 78,
        r"the category of ``total maps'' over a given category of partial",
        r"the category of ``\erratum{partial} maps'' over a given category of \erratum{total}",
        "Kleisli category of lifting on total maps is partial maps",
    ),
    ErratumRule(
        "4.7", 4, 80,
        r"\gamma_{a,b}\circ\gamma_{b,a}&=\id_{b,a}",
        r"\gamma_{a,b}\circ\gamma_{b,a}&=\erratum{\id_{b\otimes a}}",
        "Identity on b tensor a",
    ),
    ErratumRule(
        "4.8", 4, 81,
        r"\otimes \colon C^{\otimes}(\mathbf{N})\to C^{\otimes}(\mathbf{N})",
        r"\otimes \colon C^{\otimes}(\mathbf{N})\erratum{\times C^{\otimes}(\mathbf{N})}\to C^{\otimes}(\mathbf{N})",
        "Missing second factor in domain of bifunctor",
    ),
    ErratumRule(
        "4.9", 4, 83,
        r"f\circ\delta'&=(f\otimes f)\circ\delta",
        r"\erratum{\delta'\circ f}&=(f\otimes f)\circ\delta",
        "Comonoid morphism equation is delta' o f = (f x f) o delta",
    ),
    ErratumRule(
        "4.10", 4, 84,
        r"\Rightarrow \colon \cat{C}\times\cat{C}\to\cat{C}",
        r"\Rightarrow \colon \erratum{\cat{C}^{\mathbf{op}}}\times\cat{C}\to\cat{C}",
        "Internal hom is contravariant in first argument",
    ),
    ErratumRule(
        "4.11", 4, 85,
        r"\partial'_{0}\circ h=g\circ\partial'_{0}",
        r"\partial'_{0}\circ h=g\circ\erratum{\partial_{0}}",
        "RHS uses partial_0, not partial'_0",
    ),
    ErratumRule(
        "4.12", 4, 89,
        r"\inferrule[(\bot,l)]{\Gamma\vdash\Delta}{\Gamma\vdash\bot,\Delta}",
        r"\inferrule[\erratum{(\bot,r)}]{\Gamma\vdash\Delta}{\Gamma\vdash\bot,\Delta}",
        "Right introduction rule for bot is (bot, r)",
    ),
    # --- Chapter 5 ---
    ErratumRule(
        "5.1", 5, 95,
        r"unique $f' \colon c\to c'$ such that",
        r"unique $f' \colon \erratum{c'\to c}$ such that",
        "Direction of f' is c' -> c",
    ),
    ErratumRule(
        "5.2", 5, 95,
        r"$f=\eval\circ\Lambda(f)$",
        r"$f=\eval\circ\erratum{(\Lambda(f)\times\id_{a})}$",
        "Missing x id_a in eval equation",
    ),
    ErratumRule(
        "5.3", 5, 97,
        r"\mathrm{ex}_{a}\in\cat{C}_{\mathbf{t}}[a^{\circ},a]",
        r"\mathrm{ex}_{a}\in\erratum{\cat{C}}[a^{\circ},a]",
        "ex_a is a partial morphism in C, not total in C_t",
    ),
    ErratumRule(
        "5.4", 5, 99,
        r"u\in\cat{D}[d,Fc']$",
        r"u\in\cat{D}[d,\erratum{G}c']$",
        "Codomain is Gc', not Fc'",
    ),
    ErratumRule(
        "5.5", 5, 99,
        r"\forall f\in\cat{D}[d,Fc']",
        r"\forall f\in\cat{D}[d,\erratum{G}c']",
        "Codomain is Gc', not Fc'",
    ),
    ErratumRule(
        "5.6", 5, 101,
        r"\forall f\in\cat{D}[d,Fc]",
        r"\forall f\in\cat{D}[d,\erratum{G}c]",
        "Codomain is Gc, not Fc",
    ),
    ErratumRule(
        "5.7", 5, 102,
        r"$(G(h)\circ f\circ g)=h\circ\phi(f\circ g)$",
        r"$\erratum{\phi}(G(h)\circ f\circ g)=h\circ\phi(f\circ g)$",
        "Missing phi on LHS",
    ),
    ErratumRule(
        "5.8", 5, 103,
        r"\tau_{d,c}^{-1}(f)\circ h=\tau_{d,c}^{-1}(f\circ F(h))",
        r"\tau_{d,c}^{-1}(f)\circ h=\erratum{\tau_{d',c}^{-1}}(f\circ F(h))",
        "RHS index is d', c",
    ),
    ErratumRule(
        "5.9", 5, 104,
        r"(\_^{a})(g)&=\Lambda(\eval_{a,b}\circ g)",
        r"(\_^{a})(g)&=\Lambda(\erratum{g\circ\eval_{a,b}})",
        "Composition in (_^a)(g) must be g o eval_{a,b}",
    ),
    ErratumRule(
        "5.10", 5, 104,
        r"\tau(f\circ\mathrm{ex}_{a})",
        r"\tau(f\circ\erratum{\mathrm{ex}_{b}})",
        "Index on ex must be b, not a",
    ),
    ErratumRule(
        "5.11", 5, 106,
        r"for any $g\in\cat{C}[d,G(c)]",
        r"for any $g\in\erratum{\cat{D}}[d,G(c)]",
        "g is a morphism in D, not C",
    ),
    ErratumRule(
        "5.12", 5, 106,
        r"d\le_{D}g(d).",
        r"d\le_{D}g(\erratum{c}).",
        "Adjunction for posets is f(d) <= c iff d <= g(c)",
    ),
    ErratumRule(
        "5.13", 5, 106,
        r"the right adjoint of the forgetful functor",
        r"the \erratum{left} adjoint of the forgetful functor",
        "Free functor is the left adjoint of the forgetful functor",
    ),
    ErratumRule(
        "5.14", 5, 107,
        r"\Theta(F) \colon \mathbf{G}\to\cat{C}",
        r"\Theta(F) \colon \mathbf{G}\to\erratum{U(\cat{C})}",
        "Graph morphism lands in U(C)",
    ),
    ErratumRule(
        "5.15", 5, 108,
        r"(1) is given by \cref{thm:5.1.6}",
        r"(1) is given by \erratum{\cref{thm:5.1.7}}",
        "Should cite Theorem 5.1.7, not 5.1.6",
    ),
    ErratumRule(
        "5.16", 5, 111,
        r"\delta=G\eta F,\varepsilon",
        r"\delta=\erratum{F\eta G},\varepsilon",
        "Comonad comultiplication is F eta G, not G eta F",
    ),
    ErratumRule(
        "5.17", 5, 112,
        r"adjunction from $\cat{C}^{T}$ to~$\cat{C}$.",
        r"adjunction from \erratum{$\cat{C}$} to~\erratum{$\cat{C}^{T}$}.",
        "Eilenberg-Moore resolution is from C to C^T",
    ),
    ErratumRule(
        "5.18", 5, 113,
        r"adjunction from $\cat{C}^{T}$ to~$\cat{C}$,",
        r"adjunction from \erratum{$\cat{C}$} to~\erratum{$\cat{C}^{T}$},",
        "Eilenberg-Moore resolution is from C to C^T",
    ),
    ErratumRule(
        "5.19", 5, 114,
        r"for any $d\in\Mor_{\cat{D}}$",
        r"for any $d\in\erratum{\Ob_{\cat{D}}}$",
        "d is an object of D, not a morphism",
    ),
    ErratumRule(
        "5.20", 5, 114,
        r"adjunction from $\cat{C}_{T}$ to~$\cat{C}$.",
        r"adjunction from \erratum{$\cat{C}$} to~\erratum{$\cat{C}_{T}$}.",
        "Kleisli resolution is from C to C_T",
    ),
    ErratumRule(
        "5.21", 5, 120,
        r"after definition 4.3.6,",
        r"after \erratum{\cref{def:4.3.4}},",
        "Should cite Definition 4.3.4, not 4.3.6",
    ),
    ErratumRule(
        "5.22", 5, 120,
        r"\varepsilon'=I\circ\mathord{!}\varepsilon",
        r"\varepsilon'=\erratum{J}\circ\mathord{!}\varepsilon",
        "Isomorphism !t ~= 1 is denoted J, not I",
    ),
    ErratumRule(
        "5.23", 5, 123,
        r"\mathord{!}f=\phi^{-1}(\eta_{A}\circ f)$ and $f=\phi(\varepsilon_{A}\circ",
        r"\mathord{!}f=\phi^{-1}(\erratum{\eta_{B}}\circ f)$ and $f=\phi(\erratum{\varepsilon_{B}}\circ",
        "For f: A -> B, unit/counit components are at B",
    ),
    ErratumRule(
        "5.24", 5, 124,
        r"adjunction ($\Omega,\mathbf{U}$, \textbf{!}):",
        r"adjunction (\erratum{$\mathbf{U}$, \textbf{!}, $\Omega$}):",
        "Adjunction triple order is <U, !, Omega>",
    ),
    ErratumRule(
        "5.25", 5, 125,
        r"(\Omega(\fst\circ k))\otimes(\Omega(\fst\circ k))\circ\delta",
        r"(\Omega(\fst\circ k))\otimes(\Omega(\erratum{\snd}\circ k))\circ\delta",
        "Second factor should project via snd, not fst",
    ),
    # --- Chapter 6 ---
    ErratumRule(
        "6.1", 6, 127,
        r"In chapter 4, we saw that those definitions",
        r"In \erratum{chapter 5}, we saw that those definitions",
        "Universal arrows were introduced in Chapter 5",
    ),
    ErratumRule(
        "6.2", 6, 133,
        r"and coequalizers for every pair of morphisms, then every finite diagram has a limit.",
        r"and \erratum{equalizers} for every pair of morphisms, then every finite diagram has a limit.",
        "Limits require equalizers, not coequalizers",
    ),
    ErratumRule(
        "6.3", 6, 134,
        r"and corollaries 6.3.1 to 6.3.4.",
        r"and corollaries \erratum{6.3.2} to 6.3.4.",
        "6.3.1 is a Theorem; corollaries are 6.3.2-6.3.4",
    ),
    ErratumRule(
        "6.4", 6, 135,
        r"\item[(i)] 0 $xZ\cong Z$",
        r"\item[(i)] $0\times Z\cong \erratum{0}$",
        "Initial object absorbs products: 0 x Z ~= 0",
    ),
    ErratumRule(
        "6.5a", 6, 136,
        r"$(a,\{\tau_{i}\in\mathbf{A}[a,d_{i}] \mid i\in I\})$ be a limit.",
        r"$(a,\{\tau_{i}\in\erratum{\cat{C}}[a,d_{i}] \mid i\in I\})$ be a limit.",
        "Diagram lives in C, not A (first occurrence)",
    ),
    ErratumRule(
        "6.5b", 6, 136,
        r"by universality of $(a,\{\tau_{i}\in\mathbf{A}[a,d_{i}] \mid i\in I\})$, there exists",
        r"by universality of $(a,\{\tau_{i}\in\erratum{\cat{C}}[a,d_{i}] \mid i\in I\})$, there exists",
        "Diagram lives in C, not A (second occurrence)",
    ),
    ErratumRule(
        "6.6", 6, 137,
        r"is a limit for ($\{F^{i+1}$",
        r"is a \erratum{colimit} for ($\{F^{i+1}$",
        "Thm. 6.5.2 constructs an omega-colimit, not limit",
    ),
    # --- Chapter 7 ---
    ErratumRule(
        "7.1", 7, 139,
        r"A $(f) \colon F(s')\to F(s)$",
        r"A $(f) \colon \erratum{A}(s')\to \erratum{A}(s)$",
        "Indexed category is A, not F",
    ),
    ErratumRule(
        "7.2", 7, 139,
        r"objects of $S/s$ are arrows $h \colon s\to r$",
        r"objects of \erratum{$S/r$} are arrows $h \colon s\to r$",
        "Slice category over r is S/r",
    ),
    ErratumRule(
        "7.3a", 7, 153,
        r"$G(F(h))=\lambda x\in F(b)$.",
        r"$G(F(h))=\lambda x\in \erratum{G(F(b))}$.",
        "Domain of G(F(h)) is G(F(b)) (first occurrence)",
    ),
    ErratumRule(
        "7.3b", 7, 153,
        r"$\lambda x\in F(b)$.$\sigma_{1}(x,h)$",
        r"$\lambda x\in \erratum{G(F(b))}$.$\sigma_{1}(x,h)$",
        "Domain of G(F(h)) is G(F(b)) (second occurrence)",
    ),
    ErratumRule(
        "7.4", 7, 155,
        r"By theorem 2.3.6 we know",
        r"By \erratum{\cref{prop:2.3.6}} we know",
        "2.3.6 is a Proposition, not a Theorem",
    ),
    # --- Chapter 8 ---
    ErratumRule(
        "8.1", 8, 176,
        r"if $N:B\equiv y:A,x\neq y$",
        r"if $N:B\equiv \erratum{y:B},x\neq y$",
        "Variable y has type B, matching N: B",
    ),
    ErratumRule(
        "8.2", 8, 181,
        r"\inferrule[(\times,l,2)]{\Gamma,y:B\vdash M:C}{\Gamma,z:A\times B\vdash[\snd(z)/x]M:C}",
        r"\inferrule[(\times,l,2)]{\Gamma,y:B\vdash M:C}{\Gamma,z:A\times B\vdash[\snd(z)/\erratum{y}]M:C}",
        "Substitution replaces y: B, not x",
    ),
    ErratumRule(
        "8.3", 8, 192,
        r"\fst_{A,B} \colon A\times B\to B,\snd_{A,B} \colon A\times B\to A",
        r"\fst_{A,B} \colon A\times B\to \erratum{A},\snd_{A,B} \colon A\times B\to \erratum{B}",
        "Codomains of fst and snd were swapped",
    ),
    ErratumRule(
        "8.4", 8, 193,
        r"8.3.4 a respective semantic rule.",
        r"\erratum{\cref{subsec:8.3.3}} a respective semantic rule.",
        "Inference rules are in 8.3.3, not 8.3.4",
    ),
    ErratumRule(
        "8.5", 8, 203,
        r"just set send $((x^{\sigma},y^{\tau}))=x^{\sigma}$,",
        r"just set \erratum{$\snd((x^{\sigma},y^{\tau}))=y^{\tau}$},",
        "Second projection is snd and returns y^tau, not x^sigma",
    ),
    ErratumRule(
        "8.6", 8, 208,
        r"f\times g=\langle p_{1}\circ f,p_{2}\circ g\rangle",
        r"f\times g=\erratum{\langle f\circ p_{1},g\circ p_{2}\rangle}",
        "Product of morphisms is <f o p_1, g o p_2>",
    ),
    # --- Chapter 9 ---
    ErratumRule(
        "9.1", 9, 211,
        r"(\text{write }y\in\FV(M))",
        r"(\text{write }y\erratum{\notin}\FV(M))",
        "Freshness condition is y notin FV(M)",
    ),
    ErratumRule(
        "9.2", 9, 222,
        r"as in proposition 9.2.11.",
        r"as in \erratum{\cref{thm:9.2.11}}.",
        "9.2.11 is a Theorem, not a Proposition",
    ),
    ErratumRule(
        "9.3", 9, 223,
        r"\text{by lemma 14.1.3}",
        r"\text{by \erratum{\cref{lem:9.1.3}}}",
        "Book has 12 chapters; meant Lemma 9.1.3",
    ),
    ErratumRule(
        "9.4", 9, 231,
        r"$(\Leftarrow)$ by theorem 9.2.6.",
        r"$(\Leftarrow)$ by \erratum{\cref{thm:9.2.5}}.",
        "Should cite Theorem 9.2.5 (9.2.6 is a Proposition)",
    ),
    ErratumRule(
        "9.5", 9, 231,
        r"converse of corollary 9.1.12",
        r"converse of \erratum{\cref{cor:9.2.12}}",
        "Should cite Corollary 9.2.12, not 9.1.12",
    ),
    ErratumRule(
        "9.6", 9, 232,
        r"Let $\cat{C}$ be a CCC and A an object of~$\cat{C}$.",
        r"Let $\cat{C}$ be a CCC \erratum{with enough points} and $A$ an object of~$\cat{C}$.",
        "Thm. 9.5.11 requires C to have enough points",
    ),
    ErratumRule(
        "9.7", 9, 233,
        r"of $A\vdash$ $B$ and of $A\vdash B$ are given.",
        r"of $A\vdash B$ and of \erratum{$B\vdash A$} are given.",
        "Second sequent should be B |- A",
    ),
    ErratumRule(
        "9.8", 9, 240,
        r"as in lemma 9.6.11.",
        r"as in \erratum{\cref{prop:9.6.11}}.",
        "9.6.11 is a Proposition, not a Lemma",
    ),
    ErratumRule(
        "9.9", 9, 242,
        r"see theorem 9.5.2,",
        r"see \erratum{\cref{thm:9.6.19}},",
        "Reflexivity of P(R) is Theorem 9.6.19, not 9.5.2",
    ),
    ErratumRule(
        "9.10", 9, 242,
        r"for some fixed $t\in\cat{C}[T,X]$.",
        r"for some fixed $t\in\cat{C}[T,\erratum{Y}]$.",
        "T < Y gives a point t: T -> Y, not T -> X",
    ),
    ErratumRule(
        "9.11", 9, 246,
        r"(see definition 2.5.6)",
        r"(see \erratum{\cref{def:2.6.5}})",
        "Complete objects are defined in Def. 2.6.5 (Sec. 2.6)",
    ),
    ErratumRule(
        "9.12", 9, 246,
        r"in the sense of \cref{sec:2.5}.",
        r"in the sense of \erratum{\cref{sec:2.6}}.",
        "Partial maps / complete objects are in Section 2.6",
    ),
    ErratumRule(
        "9.13", 9, 246,
        r"by theorem 2.5.9,",
        r"by \erratum{\cref{thm:2.6.8}},",
        "Extension theorem is Theorem 2.6.8 (Sec. 2.6)",
    ),
    # --- Chapter 10 ---
    ErratumRule(
        "10.1", 10, 249,
        r"$\omega$-cocomplete and has a terminal object,",
        r"$\omega$-cocomplete and has an \erratum{initial} object,",
        "Thm. 6.5.2 requires an initial object, not terminal",
    ),
    ErratumRule(
        "10.2", 10, 250,
        r"covariant in the first component and contravariant in the second.",
        r"\erratum{contravariant} in the first component and \erratum{covariant} in the second.",
        "Matches Def. 10.1.2 on the very next line",
    ),
    ErratumRule(
        "10.3", 10, 250,
        r"a morphism $F^{i}$ (0), in a sense, must explain \textit{why} $F^{i}(z)$ is \textit{less than} $F^{i+1}(z)$: no information must be lost passing from $F^{i}(z)$ to $F^{i+1}(z)$.",
        r"a morphism \erratum{$F^{i}(z)$}, in a sense, must explain \textit{why} \erratum{$F^{i}(0)$} is \textit{less than} \erratum{$F^{i+1}(0)$}: no information must be lost passing from \erratum{$F^{i}(0)$} to \erratum{$F^{i+1}(0)$}.",
        "Objects F^i(0) and morphisms F^i(z) were swapped",
    ),
    ErratumRule(
        "10.4", 10, 251,
        r"(f_{j}^{+},f_{j}^{-})\circ(\delta_{j+1},\gamma_{j+1})=(\delta_{j},\gamma_{j})",
        r"\erratum{(\delta_{j+1},\gamma_{j+1})\circ(f_{j}^{+},f_{j}^{-})}=(\delta_{j},\gamma_{j})",
        "Composition order was reversed",
    ),
    ErratumRule(
        "10.5", 10, 252,
        r"h\circ\gamma_{i}=g_{i}^{-}$ and $\gamma_{i}\circ h=g_{i}^{+}$",
        r"\erratum{\gamma_{i}\circ h=g_{i}^{-}}$ and $\erratum{h\circ g_{i}^{+}=\delta_{i}}$",
        "Original equations were ill-typed for h: L' -> L, gamma_i: L -> D_i",
    ),
    ErratumRule(
        "10.6", 10, 253,
        r"Prove that $t$ is terminal in $\cat{C}^{\mathbf{Prj}}$ too.",
        r"Prove that $t$ is \erratum{initial} in $\cat{C}^{\mathbf{Prj}}$ too.",
        "Terminal t in C is initial (not terminal) in C^Prj",
    ),
    ErratumRule(
        "10.7", 10, 257,
        r"Since it has coequalizers for every pair of objects, it has limits",
        r"Since it has \erratum{equalizers} for every pair of \erratum{morphisms}, it has limits",
        "Limits require equalizers of parallel pairs of morphisms",
    ),
    # --- Chapter 11 ---
    ErratumRule(
        "11.1", 11, 264,
        r"at the end of 11.2 (see also 11.5.1).",
        r"at the end of \erratum{\cref{sec:11.1}} (see also 11.5.1).",
        "Informal discussion is at the end of Section 11.1",
    ),
    ErratumRule(
        "11.2", 11, 269,
        r"\mathrm{SND}o\mathrm{FST}^{n-i}",
        r"\mathrm{SND}\circ\mathrm{FST}^{\erratum{m}-i}",
        "Context E has length m, not n",
    ),
    ErratumRule(
        "11.3", 11, 271,
        r"[\sigma,c]:[e,c]\to[e,c']",
        r"[\sigma,c]:[e,c]\to\erratum{[e',c]}",
        "Reindexing along sigma: e' -> e lands in [e', c]",
    ),
    ErratumRule(
        "11.4", 11, 272,
        r"&=[e,x]([\sigma,c](\tau),[\sigma,c](\gamma))",
        r"&=\erratum{[e',x]}([\sigma,c](\tau),[\sigma,c](\gamma))",
        "Product is taken in [e', c]",
    ),
    ErratumRule(
        "11.5", 11, 274,
        r"for every $\gamma \colon e\to e',[\gamma,c]",
        r"for every $\gamma \colon \erratum{e'\to e},[\gamma,c]",
        "Contravariance requires gamma: e' -> e",
    ),
    ErratumRule(
        "11.6", 11, 274,
        r"For every $\gamma \colon e\to e'$,",
        r"For every $\gamma \colon \erratum{e'\to e}$,",
        "Contravariance requires gamma: e' -> e",
    ),
    ErratumRule(
        "11.7", 11, 274,
        r"\underline{G}_{1}(e)&=\Mor_{A(e)}",
        r"\underline{G}_{1}(e)&=\Mor_{\erratum{G(e)}}",
        "Indexed category is G(e), not A(e)",
    ),
    ErratumRule(
        "11.8", 11, 276,
        r"by \cref{lem:11.6.12}, where",
        r"by \erratum{\cref{lem:11.6.11}}, where",
        "Self-reference to Lemma 11.6.12; meant Lemma 11.6.11",
    ),
    ErratumRule(
        "11.9", 11, 277,
        r"by proposition 11.6.11.",
        r"by \erratum{\cref{prop:11.6.10}}.",
        "Should cite Proposition 11.6.10, not 11.6.11",
    ),
    # --- Chapter 12 ---
    ErratumRule(
        "12.1", 12, 280,
        r"\text{ implies }[MP]\mathsf{T}[MQ]",
        r"\text{ implies }[MP]\mathsf{T}[\erratum{N}Q]",
        "Extensionality relates [MP] and [NQ]",
    ),
    ErratumRule(
        "12.2", 12, 283,
        r"realizer $m$ for $\langle F,\tau,G\rangle$.",
        r"realizer $m$ for $\erratum{\langle \tau,F,G\rangle}$.",
        "Triple order is <tau, F, G>",
    ),
    ErratumRule(
        "12.3", 12, 283,
        r"\mathbf{M}_{*}=([\mathbf{M}_{\mathbf{o}}\to\mathbf{M}_{\mathbf{o}}],[\mathbf{M}_{\mathbf{1}}\to\mathbf{M}_{\mathbf{1}}]",
        r"\mathbf{M}_{*}=([\mathbf{M}_{\mathbf{o}}\to\mathbf{M}_{\mathbf{o}}],[\erratum{\mathbf{M}_{\mathbf{o}}}\to\mathbf{M}_{\mathbf{1}}]",
        "Object of morphisms is [M_o -> M_1]",
    ),
    ErratumRule(
        "12.4", 12, 284,
        r"G(A))\enspace n\cdot q$)",
        r"G(A))\enspace \erratum{m}\cdot q$)",
        "Realizer applied to q is m, not n",
    ),
    ErratumRule(
        "12.5", 12, 284,
        r"functor $G$ in 12.2.1);",
        r"functor $G$ in \erratum{\cref{def:11.2.1}});",
        "External model definition is Def. 11.2.1, not 12.2.1",
    ),
    ErratumRule(
        "12.6", 12, 285,
        r"than $\int\mathbf{G}$ is Cartesian closed.",
        r"\erratum{then $\Gamma\in\mathrm{Cat}(\int\mathbf{G})$ is internally} Cartesian closed.",
        "Grothendieck completion int(G) is not CCC; internal category Gamma is",
    ),
    ErratumRule(
        "12.7", 12, 288,
        r"G(e')[\tau\circ\fst,\forall([,]_{0}\circ\alpha)]",
        r"G(e')[\erratum{\tau},\forall([,]_{0}\circ\alpha)]",
        "Adjunction removes o fst from first hom argument in G(e')",
    ),
    ErratumRule(
        "12.8", 12, 288,
        r"G(e')[\tau\circ\fst,\forall([,]_{0}\circ\eval)",
        r"G(e')[\erratum{\tau},\forall([,]_{0}\circ\eval)",
        "Adjunction removes o fst from first hom argument in G(e')",
    ),
)

_PAGE_MARKER_RE = re.compile(r"(?:Source PDF page|continued on source page)\s+(\d+)")


def apply_errata_to_chapter(
    chapter_num: int,
    lines: list[str],
) -> tuple[list[str], list[str], list[str]]:
    """Apply all page-scoped verified errata rules for `chapter_num`.

    Returns ``(updated_lines, applied_ids, unmatched_ids)``. Each rule matches only
    within its exact source PDF page slice (or adjacent ±1 page if a paragraph wraps
    across a page boundary) so rules never trigger unintended edits elsewhere.
    """
    rules = [r for r in ERRATA_RULES if r.chapter == chapter_num]
    if not rules:
        return list(lines), [], []

    out = list(lines)
    # Map each line index to its active source PDF page number
    line_pages: list[int] = []
    cur_page = 0
    for ln in out:
        m = _PAGE_MARKER_RE.search(ln)
        if m:
            cur_page = int(m.group(1))
        line_pages.append(cur_page)

    applied: list[str] = []
    unmatched: list[str] = []

    for rule in rules:
        matched = False
        # First pass: exact source PDF page; fallback: ±1 page (for cross-page merged paragraphs)
        for tol in (0, 1):
            for idx, ln in enumerate(out):
                if abs(line_pages[idx] - rule.page) <= tol and rule.find in ln:
                    out[idx] = ln.replace(rule.find, rule.replace, 1)
                    applied.append(rule.erratum_id)
                    matched = True
                    break
            if matched:
                break
        if not matched:
            unmatched.append(rule.erratum_id)

    return out, applied, unmatched
