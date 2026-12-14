"""Isolated Docling conversion.

Docling (with torch layout/table models) is memory-heavy. Running it inside the long-lived
indexing worker risked unbounded stalls on low-memory machines, so PDF/DOCX conversion runs in a
child process with a hard timeout. One child converts all documents of a job (model load paid
once), prints JSON results, and exits - releasing all torch memory. A document that fails or
times out is reported as failed; indexing of the remaining files continues.

CLI (internal):  python -m app.loaders.docling_runner < request.json > result.json
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)
BACKEND_DIR = Path(__file__).resolve().parents[2]
PER_DOC_SECONDS = 300
BASE_SECONDS = 420  # interpreter + torch/model import on slow disks


def _cache_path(p: Path) -> Path:
    import hashlib

    s = get_settings()
    h = hashlib.sha256(p.read_bytes() + f"|ocr={s.docling_enable_ocr}|tok={s.doc_chunk_target_tokens}|v1".encode()).hexdigest()
    return s.project_root / "data" / "cache" / "docling" / f"{h}.json"


def convert_many(paths: list[Path]) -> dict[str, dict]:
    """Return {str(path): {"items": [...], "page_count": n} | {"error": "..."}}.

    Successful conversions are cached by content hash (+ options), so identical documents are never
    converted twice (re-uploads, refreshes, other repositories)."""
    if not paths:
        return {}
    out: dict[str, dict] = {}
    todo: list[Path] = []
    for p in paths:
        cp = _cache_path(p)
        if cp.is_file():
            try:
                out[str(p)] = json.loads(cp.read_text(encoding="utf-8"))
                continue
            except ValueError:
                pass
        todo.append(p)
    if todo:
        fresh = _convert_uncached(todo)
        for p in todo:
            res = fresh.get(str(p), {"error": "no result"})
            out[str(p)] = res
            if "error" not in res:
                cp = _cache_path(p)
                cp.parent.mkdir(parents=True, exist_ok=True)
                cp.write_text(json.dumps(res), encoding="utf-8")
    return out


def _convert_uncached(paths: list[Path]) -> dict[str, dict]:
    s = get_settings()
    req = {"paths": [str(p) for p in paths], "ocr": s.docling_enable_ocr, "max_tokens": s.doc_chunk_target_tokens}
    timeout = BASE_SECONDS + PER_DOC_SECONDS * len(paths)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "TOKENIZERS_PARALLELISM": "false", "HF_HUB_DISABLE_PROGRESS_BARS": "1"}
    try:
        proc = subprocess.run([sys.executable, "-m", "app.loaders.docling_runner"], input=json.dumps(req), cwd=str(BACKEND_DIR),
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {str(p): {"error": f"Docling conversion timed out after {timeout}s"} for p in paths}
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()[-3:]
        return {str(p): {"error": f"Docling subprocess failed: {' | '.join(tail)[:400]}"} for p in paths}
    try:
        out = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {str(p): {"error": "Docling subprocess returned no result"} for p in paths}
    return out


def _main() -> None:
    req = json.loads(sys.stdin.read())
    from docling.chunking import HybridChunker
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions()
    opts.do_ocr = bool(req.get("ocr"))
    opts.do_table_structure = True
    converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    chunker = HybridChunker(max_tokens=int(req.get("max_tokens") or 650), merge_peers=True)
    results: dict[str, dict] = {}
    for p in req["paths"]:
        try:
            doc = converter.convert(p).document
            items = []
            for ch in chunker.chunk(dl_doc=doc):
                pages = sorted({pr.page_no for it in (ch.meta.doc_items or []) for pr in (it.prov or [])})
                items.append({"text": ch.text, "headings": list(ch.meta.headings or []), "pages": pages})
            results[p] = {"items": items, "page_count": len(doc.pages) if getattr(doc, "pages", None) else None}
        except Exception as exc:  # noqa: BLE001 - report per document
            results[p] = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}
    sys.stdout.write("\n" + json.dumps(results) + "\n")


if __name__ == "__main__":
    _main()
