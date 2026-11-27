"""Loader for declarative book profiles and source-derived structural corrections."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_PROFILE_DIR = (
    Path(__file__).resolve().parents[2] / "profiles" / "categories-types-structures"
)


@dataclass(frozen=True)
class BookProfile:
    """Declarative typography, geometry, and structural rules for the target book."""

    raw: dict[str, Any]
    corrections: dict[str, Any] = field(default_factory=dict)

    @property
    def expected_sha256(self) -> str:
        return str(self.raw.get("book", {}).get("expected_sha256", ""))

    @property
    def header_y_max(self) -> float:
        return float(self.raw.get("page_geometry", {}).get("header_y_max", 68.0))

    @property
    def footer_y_min(self) -> float:
        return float(self.raw.get("page_geometry", {}).get("footer_y_min", 780.0))

    @property
    def body_font_size(self) -> float:
        return float(self.raw.get("typography", {}).get("body_font_size", 12.0))

    @property
    def script_shift_threshold(self) -> float:
        return float(self.raw.get("typography", {}).get("script_shift_threshold", 1.4))

    @property
    def line_cluster_tolerance(self) -> float:
        return float(self.raw.get("typography", {}).get("line_cluster_tolerance", 5.5))

    @property
    def paragraph_gap_threshold(self) -> float:
        return float(self.raw.get("typography", {}).get("paragraph_gap_threshold", 20.5))

    @property
    def vector_diagram_pages(self) -> set[int]:
        return {int(entry["page"]) for entry in self.corrections.get("vector_diagram_pages", [])}

    @property
    def overbrace_pages(self) -> set[int]:
        return {int(entry["page"]) for entry in self.corrections.get("overbrace_pages", [])}

    @property
    def table_specs(self) -> dict[int, dict[str, Any]]:
        return {int(entry["page"]): entry for entry in self.corrections.get("table_pages", [])}

    @property
    def theorem_keywords(self) -> tuple[str, ...]:
        return tuple(self.raw.get("theorem_keywords", []))

    @property
    def sans_serif_math_tokens(self) -> set[str]:
        return set(self.raw.get("sans_serif_math_tokens", []))

    @property
    def bold_category_tokens(self) -> set[str]:
        return set(self.raw.get("bold_category_tokens", []))

    @property
    def bibliography_start_page(self) -> int:
        return int(self.raw.get("sections", {}).get("bibliography_pages", [290, 300])[0])


def load_profile(profile_dir: Path | None = None) -> BookProfile:
    """Load profile.yaml and corrections.yaml deterministically."""
    base = profile_dir or DEFAULT_PROFILE_DIR
    profile_path = base / "profile.yaml"
    corr_path = base / "corrections.yaml"
    raw = yaml.safe_load(profile_path.read_text(encoding="utf-8")) if profile_path.exists() else {}
    corr = yaml.safe_load(corr_path.read_text(encoding="utf-8")) if corr_path.exists() else {}
    return BookProfile(raw=raw or {}, corrections=corr or {})
