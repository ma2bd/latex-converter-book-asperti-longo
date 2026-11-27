"""Commutative diagram reconstruction (vector & 1-bit raster -> tikz-cd) and local vector fallbacks."""

from .fallback import generate_bitmap_vector_fallback
from .raster_parser import RasterDiagramResult, parse_raster_diagram
from .vector_parser import DiagramEdge, DiagramGraph, DiagramNode, parse_vector_diagrams

__all__ = [
    "DiagramEdge",
    "DiagramGraph",
    "DiagramNode",
    "RasterDiagramResult",
    "generate_bitmap_vector_fallback",
    "parse_raster_diagram",
    "parse_vector_diagrams",
]
