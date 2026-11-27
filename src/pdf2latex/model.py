"""Core typed data models for the deterministic PDF-to-LaTeX pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Disposition(str, Enum):
    """Explicit accounting state for every source glyph."""

    PENDING = "pending"
    EMITTED = "emitted"
    COMBINED = "combined"
    EXCLUDED = "excluded"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True)
class BBox:
    """Normalized top-down PDF bounding box in points (rounded to 2 decimals)."""

    x0: float
    y0: float
    x1: float
    y1: float

    @classmethod
    def from_seq(cls, seq: Any) -> "BBox":
        return cls(
            x0=round(float(seq[0]), 2),
            y0=round(float(seq[1]), 2),
            x1=round(float(seq[2]), 2),
            y1=round(float(seq[3]), 2),
        )

    @property
    def width(self) -> float:
        return round(max(0.0, self.x1 - self.x0), 2)

    @property
    def height(self) -> float:
        return round(max(0.0, self.y1 - self.y0), 2)

    @property
    def cx(self) -> float:
        return round((self.x0 + self.x1) * 0.5, 2)

    @property
    def cy(self) -> float:
        return round((self.y0 + self.y1) * 0.5, 2)

    def intersects(self, other: "BBox", pad: float = 0.0) -> bool:
        return not (
            self.x1 + pad < other.x0
            or other.x1 + pad < self.x0
            or self.y1 + pad < other.y0
            or other.y1 + pad < self.y0
        )

    def contains_point(self, x: float, y: float, pad: float = 0.0) -> bool:
        return (self.x0 - pad <= x <= self.x1 + pad) and (self.y0 - pad <= y <= self.y1 + pad)

    def union(self, other: "BBox") -> "BBox":
        return BBox(
            x0=min(self.x0, other.x0),
            y0=min(self.y0, other.y0),
            x1=max(self.x1, other.x1),
            y1=max(self.y1, other.y1),
        )

    def expanded(self, dx: float, dy: float | None = None) -> "BBox":
        dy = dx if dy is None else dy
        return BBox(
            x0=round(self.x0 - dx, 2),
            y0=round(self.y0 - dy, 2),
            x1=round(self.x1 + dx, 2),
            y1=round(self.y1 + dy, 2),
        )

    def to_dict(self) -> list[float]:
        return [self.x0, self.y0, self.x1, self.y1]


@dataclass
class Glyph:
    """Single source glyph extracted from a PDF page with full provenance."""

    glyph_id: str
    page: int
    char: str
    codepoint: int
    font: str
    size: float
    flags: int
    bbox: BBox
    origin_x: float
    baseline_y: float
    color: int
    render_order: int
    underlined: bool = False
    disposition: Disposition = Disposition.PENDING
    disposition_reason: str = ""

    @property
    def is_bold(self) -> bool:
        return "Bold" in self.font or bool(self.flags & 16)

    @property
    def is_italic(self) -> bool:
        return "Italic" in self.font or "Oblique" in self.font or bool(self.flags & 2)

    @property
    def is_symbol(self) -> bool:
        return "Symbol" in self.font

    @property
    def is_sans(self) -> bool:
        return "Helvetica" in self.font

    @property
    def is_mono(self) -> bool:
        return "Courier" in self.font

    def mark(self, disposition: Disposition, reason: str = "") -> None:
        self.disposition = disposition
        self.disposition_reason = reason

    def to_dict(self) -> dict[str, Any]:
        return {
            "glyph_id": self.glyph_id,
            "page": self.page,
            "char": self.char,
            "codepoint": self.codepoint,
            "font": self.font,
            "size": self.size,
            "flags": self.flags,
            "bbox": self.bbox.to_dict(),
            "origin_x": self.origin_x,
            "baseline_y": self.baseline_y,
            "render_order": self.render_order,
            "underlined": self.underlined,
            "disposition": self.disposition.value,
            "disposition_reason": self.disposition_reason,
        }


@dataclass
class VectorPath:
    """Vector drawing primitive extracted from a PDF page."""

    path_id: str
    page: int
    bbox: BBox
    ops: list[str]
    points: list[tuple[float, float]]
    stroke_color: tuple[float, ...] | None
    fill_color: tuple[float, ...] | None
    stroke_width: float | None
    seqno: int
    role: str = "unclassified"  # white_bg, underline, rule_bar, overbrace, diagram_shaft, diagram_head

    @property
    def is_white_bg(self) -> bool:
        return (
            self.fill_color is not None
            and all(c >= 0.99 for c in self.fill_color)
            and self.stroke_color is None
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "path_id": self.path_id,
            "page": self.page,
            "bbox": self.bbox.to_dict(),
            "ops": self.ops,
            "stroke_color": list(self.stroke_color) if self.stroke_color else None,
            "fill_color": list(self.fill_color) if self.fill_color else None,
            "stroke_width": self.stroke_width,
            "role": self.role,
        }


@dataclass
class RasterImage:
    """Embedded raster bitmap image extracted from a PDF page."""

    image_id: str
    page: int
    xref: int
    bbox: BBox
    pixel_width: int
    pixel_height: int
    fallback_relpath: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "image_id": self.image_id,
            "page": self.page,
            "xref": self.xref,
            "bbox": self.bbox.to_dict(),
            "pixel_width": self.pixel_width,
            "pixel_height": self.pixel_height,
            "fallback_relpath": self.fallback_relpath,
        }


@dataclass
class PageIR:
    """Complete normalized geometric IR for a single source PDF page."""

    page: int
    width: float
    height: float
    glyphs: list[Glyph] = field(default_factory=list)
    paths: list[VectorPath] = field(default_factory=list)
    images: list[RasterImage] = field(default_factory=list)
    running_header: str = ""
    printed_page_label: str = ""
    diagnostics: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "width": self.width,
            "height": self.height,
            "running_header": self.running_header,
            "printed_page_label": self.printed_page_label,
            "glyph_count": len(self.glyphs),
            "path_count": len(self.paths),
            "image_count": len(self.images),
            "glyphs": [g.to_dict() for g in self.glyphs],
            "paths": [p.to_dict() for p in self.paths],
            "images": [i.to_dict() for i in self.images],
            "diagnostics": self.diagnostics,
        }


@dataclass
class Diagnostic:
    """Structured diagnostic event for unresolved or noteworthy source regions."""

    page: int
    kind: str
    message: str
    bbox: BBox | None = None
    glyph_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "kind": self.kind,
            "message": self.message,
            "bbox": self.bbox.to_dict() if self.bbox else None,
            "glyph_ids": self.glyph_ids,
        }
