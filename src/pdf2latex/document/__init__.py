"""Full-book semantic document assembly across pages, chapters, environments, and bibliography."""

from __future__ import annotations

from .assembler import AssembledBook, ChapterDoc, assemble_document

__all__ = ["AssembledBook", "ChapterDoc", "assemble_document"]
