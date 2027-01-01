from __future__ import annotations

from dataclasses import dataclass
import re
from pathlib import Path


DEFAULT_CHUNK_SIZE = 4_000
DEFAULT_CHUNK_OVERLAP = 400


@dataclass(frozen=True)
class MarkdownChunk:
    chunk_index: int
    chunk_text: str
    start_offset: int
    end_offset: int
    token_count: int
    section_title: str | None


def _section_title(markdown: str, start_offset: int) -> str | None:
    headings = [
        (match.start(), match.group(1).strip())
        for match in re.finditer(r"(?m)^#{1,6}\s+(.+)$", markdown)
    ]
    current = None
    for heading_offset, title in headings:
        if heading_offset > start_offset:
            break
        current = title
    return current


def _table_ranges(markdown: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    start: int | None = None
    offset = 0

    for line in markdown.splitlines(keepends=True):
        in_table = bool(re.match(r"^\s*\|.*\|\s*$", line))
        if in_table and start is None:
            start = offset
        elif not in_table and start is not None:
            ranges.append((start, offset))
            start = None
        offset += len(line)

    if start is not None:
        ranges.append((start, len(markdown)))
    return ranges


def _table_at(offset: int, ranges: list[tuple[int, int]]) -> tuple[int, int] | None:
    for start, end in ranges:
        if start <= offset < end:
            return start, end
    return None


def chunk_markdown(
    markdown: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[MarkdownChunk]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be non-negative and smaller than chunk_size")
    if not markdown:
        return []

    table_ranges = _table_ranges(markdown)
    chunks: list[MarkdownChunk] = []
    start = 0
    while start < len(markdown):
        containing_table = _table_at(start, table_ranges)
        if containing_table is not None:
            start = containing_table[0]

        end = min(start + chunk_size, len(markdown))
        if end < len(markdown):
            containing_table = _table_at(end, table_ranges)
            if containing_table is not None:
                end = containing_table[1]
            else:
                paragraph = markdown.rfind("\n\n", start, end)
                line = markdown.rfind("\n", start, end)
                boundary = max(paragraph, line)
                if boundary > start:
                    end = boundary

        chunk_text = markdown[start:end].strip()
        if chunk_text:
            chunks.append(
                MarkdownChunk(
                    chunk_index=len(chunks),
                    chunk_text=chunk_text,
                    start_offset=start,
                    end_offset=end,
                    token_count=max(1, len(chunk_text) // 4),
                    section_title=_section_title(markdown, start),
                )
            )

        if end >= len(markdown):
            break
        next_start = max(start + 1, end - overlap)
        containing_table = _table_at(next_start, table_ranges)
        if containing_table is not None:
            next_start = end
        start = next_start

    return chunks


def read_markdown(path: Path) -> str:
    return path.read_text(encoding="utf-8")
