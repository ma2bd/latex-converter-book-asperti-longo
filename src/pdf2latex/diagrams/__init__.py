"""Commutative diagram reconstruction (vector -> tikz-cd) and bitmap vector fallbacks."""

from .fallback import generate_bitmap_vector_fallback
from .vector_parser import DiagramEdge, DiagramGraph, DiagramNode, parse_vector_diagrams

__all__ = [
    "DiagramEdge",
    "DiagramGraph",
    "DiagramNode",
    "generate_bitmap_vector_fallback",
    "parse_vector_diagrams",
]
