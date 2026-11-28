"""Deterministic multi-file LaTeX project emitter."""

from .errata import ERRATA_RULES, ErratumRule, apply_errata_to_chapter
from .latex_emitter import emit_latex_project

__all__ = ["ERRATA_RULES", "ErratumRule", "apply_errata_to_chapter", "emit_latex_project"]
