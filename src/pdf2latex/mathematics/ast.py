"""Structured AST nodes for mathematical expressions and mixed prose/math lines."""

from __future__ import annotations

from dataclasses import dataclass, field


class MathNode:
    """Base class for structured mathematical AST nodes."""


@dataclass
class SequenceNode(MathNode):
    items: list[MathNode] = field(default_factory=list)


@dataclass
class SymbolNode(MathNode):
    latex: str
    kind: str = "symbol"  # symbol, operator, relation, delimiter, composition
    glyph_ids: list[str] = field(default_factory=list)


@dataclass
class IdentifierNode(MathNode):
    name: str
    style: str = "normal"  # normal, bf, sf, rm, it, tt
    glyph_ids: list[str] = field(default_factory=list)


@dataclass
class ScriptNode(MathNode):
    base: MathNode
    sub: MathNode | None = None
    sup: MathNode | None = None


@dataclass
class UnderlineNode(MathNode):
    body: MathNode


@dataclass
class OverbraceNode(MathNode):
    body: MathNode
    label: MathNode | None = None


@dataclass
class DelimitedNode(MathNode):
    left: str
    right: str
    body: MathNode


@dataclass
class InferenceRuleNode(MathNode):
    premises: list[MathNode] = field(default_factory=list)
    conclusion: MathNode = field(default_factory=SequenceNode)
    name: str | None = None
    side_condition: str | None = None


@dataclass
class TextSegment:
    """Prose text segment with explicit style and glyph provenance."""

    text: str
    bold: bool = False
    italic: bool = False
    underlined: bool = False
    glyph_ids: list[str] = field(default_factory=list)


@dataclass
class InlineMathNode:
    """Inline mathematical expression embedded inside prose."""

    expr: MathNode
