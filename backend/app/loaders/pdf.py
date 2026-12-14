"""PDFLoader / Docling integration.

Docling converts PDFs (and DOCX via OfficeDocumentLoader) into a structured DoclingDocument;
Docling's HybridChunker then produces structure-aware chunks whose provenance carries page
numbers and heading paths. OCR for scanned PDFs is configurable (DOCLING_ENABLE_OCR).
Conversion runs in an isolated child process with a timeout (see docling_runner.py); the indexer
prefetches all documents of a job in one child process. Source code is never routed here.
If conversion fails the file is marked as failed - there is no silent substitute parser.
"""
from __future__ import annotations

from pathlib import Path

from app.ingestion.secret_scanner import redact_text
from app.loaders.base import BaseLoader, LoadContext, LoadedDocument, new_document_id
from app.loaders.docling_runner import convert_many

# Filled by the indexer with results of one batched conversion: {str(abs_path): result}
PREFETCHED: dict[str, dict] = {}


class DoclingConversionError(RuntimeError):
    pass


def docling_load(path: Path, rel_path: str, language: str, category: str, ctx: LoadContext) -> list[LoadedDocument]:
    res = PREFETCHED.pop(str(path), None) or convert_many([path]).get(str(path), {"error": "no result"})
    if "error" in res:
        raise DoclingConversionError(res["error"])
    items = []
    redactions = 0
    for it in res["items"]:
        text, f = redact_text(it["text"])
        redactions += len(f)
        items.append({**it, "text": text})
    return [LoadedDocument(
        document_id=new_document_id(ctx.snapshot_id, rel_path), workspace_id=ctx.workspace_id,
        repository_id=ctx.repository_id, snapshot_id=ctx.snapshot_id, source_type=category, file_path=rel_path,
        language=language, content="\n\n".join(i["text"] for i in items), commit_sha=ctx.commit_sha,
        source_url=f"{ctx.source_url_base}/{rel_path}" if ctx.source_url_base else None,
        metadata={"docling_chunks": items, "page_count": res.get("page_count"), "secrets_redacted": redactions,
                  "parse_status": "DOCLING"})]


class PDFLoader(BaseLoader):
    def load(self, path: Path, rel_path: str, language: str | None, category: str, ctx: LoadContext) -> list[LoadedDocument]:
        return docling_load(path, rel_path, "pdf", category, ctx)
