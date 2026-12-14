"""Strategy G: line-aware fallback splitting for unsupported languages or parse failures.

Prefers to break at blank lines, never splits inside a line, preserves original line numbers and
marks every produced chunk as fallback-parsed. No symbols are invented.
"""
from __future__ import annotations

from app.core.config import get_settings
from app.loaders.base import ChunkDraft, estimate_tokens


def split_lines(text: str, start_line: int, end_line: int, target_tokens: int, max_tokens: int,
                overlap_tokens: int) -> list[tuple[int, int]]:
    """Split the 1-based inclusive line range into (start, end) ranges within the token budget."""
    lines = text.split("\n")
    ranges: list[tuple[int, int]] = []
    cur_start = start_line
    cur_tokens = 0
    last_blank: int | None = None
    ln = start_line
    while ln <= end_line:
        line_tokens = estimate_tokens(lines[ln - 1]) + 1 if ln - 1 < len(lines) else 1
        if cur_tokens + line_tokens > max_tokens and ln > cur_start:
            cut = last_blank if (last_blank and last_blank > cur_start and cur_tokens > target_tokens // 2) else ln - 1
            ranges.append((cur_start, cut))
            # overlap: step back a few lines (bounded by overlap tokens) but always make progress
            back, tok = cut, 0
            while back > cur_start + 1 and tok < overlap_tokens:
                tok += estimate_tokens(lines[back - 1]) + 1
                back -= 1
            next_start = max(cut + 1 - (cut - back), cur_start + 1) if overlap_tokens else cut + 1
            next_start = min(next_start, cut + 1)
            cur_start = next_start
            cur_tokens = sum(estimate_tokens(lines[i - 1]) + 1 for i in range(cur_start, ln))
            last_blank = None
            continue
        cur_tokens += line_tokens
        if ln - 1 < len(lines) and not lines[ln - 1].strip():
            last_blank = ln
        if cur_tokens >= target_tokens and last_blank and last_blank > cur_start and ln == last_blank:
            ranges.append((cur_start, ln))
            cur_start, cur_tokens, last_blank = ln + 1, 0, None
        ln += 1
    if cur_start <= end_line:
        if any(lines[i - 1].strip() for i in range(cur_start, min(end_line, len(lines)) + 1)):
            ranges.append((cur_start, end_line))
    return ranges


def fallback_chunks(text: str, path: str, language: str | None, source_type: str, reason: str) -> list[ChunkDraft]:
    s = get_settings()
    lines = text.split("\n")
    total = len(lines)
    out: list[ChunkDraft] = []
    for i, (a, b) in enumerate(split_lines(text, 1, total, s.code_chunk_target_tokens, s.code_chunk_max_tokens,
                                           s.code_chunk_overlap_tokens)):
        content = "\n".join(lines[a - 1:b])
        if not content.strip():
            continue
        out.append(ChunkDraft(
            source_type=source_type, chunk_kind="fallback", content=content, file_path=path, language=language,
            context_header=f"File: {path}\nLanguage: {language or 'unknown'}\n(fallback line-based chunk {i + 1})",
            start_line=a, end_line=b, segment_index=i, fallback_parsed=True, metadata={"fallback_reason": reason},
        ))
    return out
