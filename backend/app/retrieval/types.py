from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from app.database.models import DocumentChunk, SourceDocument


@dataclass(frozen=True)
class Passage:
    chunk_id: UUID
    document_id: UUID
    chunk_index: int
    page_number: int | None
    section_title: str | None
    chunk_text: str
    chunk_metadata: dict[str, Any]
    ticker: str
    company_name: str
    filing_type: str
    filing_date: date
    fiscal_year: int | None
    accession_number: str
    source_url: str


@dataclass(frozen=True)
class RankedPassage:
    passage: Passage
    rank: int


@dataclass(frozen=True)
class FusedPassage:
    passage: Passage
    score: float
    semantic_rank: int | None
    lexical_rank: int | None
    neighbors: tuple[Passage, ...] = field(default_factory=tuple)


def passage_from_models(
    chunk: DocumentChunk,
    document: SourceDocument,
) -> Passage:
    return Passage(
        chunk_id=chunk.id,
        document_id=document.id,
        chunk_index=chunk.chunk_index,
        page_number=chunk.page_number,
        section_title=chunk.section_title,
        chunk_text=chunk.chunk_text,
        chunk_metadata=chunk.chunk_metadata,
        ticker=document.ticker,
        company_name=document.company_name,
        filing_type=document.filing_type,
        filing_date=document.filing_date,
        fiscal_year=document.fiscal_year,
        accession_number=document.accession_number,
        source_url=document.source_url,
    )
