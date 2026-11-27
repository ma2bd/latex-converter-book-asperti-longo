"""Validation, coverage reporting, compilation checking, and determinism verification."""

from .validator import (
    CompilationResult,
    ValidationReport,
    check_determinism,
    compile_latex,
    render_visual_diagnostic,
    run_benchmark,
    validate_book,
    write_coverage_reports,
)

__all__ = [
    "CompilationResult",
    "ValidationReport",
    "check_determinism",
    "compile_latex",
    "render_visual_diagnostic",
    "run_benchmark",
    "validate_book",
    "write_coverage_reports",
]
