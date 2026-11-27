"""Geometric analysis: vector primitive classification, underline binding, and visual lines."""

from .lines import LineGlyph, ScriptRole, VisualLine, build_visual_lines
from .primitives import OverbraceRegion, RuleBar, classify_page_primitives

__all__ = [
    "LineGlyph",
    "OverbraceRegion",
    "RuleBar",
    "ScriptRole",
    "VisualLine",
    "build_visual_lines",
    "classify_page_primitives",
]
