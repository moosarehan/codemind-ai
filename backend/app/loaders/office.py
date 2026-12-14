"""OfficeDocumentLoader: DOCX through Docling (sections and tables preserved)."""
from __future__ import annotations

from pathlib import Path

from app.loaders.base import BaseLoader, LoadContext, LoadedDocument
from app.loaders.pdf import docling_load


class OfficeDocumentLoader(BaseLoader):
    def load(self, path: Path, rel_path: str, language: str | None, category: str, ctx: LoadContext) -> list[LoadedDocument]:
        return docling_load(path, rel_path, "docx", category, ctx)
