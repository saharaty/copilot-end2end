from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from docling.chunking import HybridChunker
from docling.datamodel.backend_options import XBRLBackendOptions
from docling.datamodel.base_models import ConversionStatus, InputFormat
from docling.document_converter import DocumentConverter, XBRLFormatOption
from docling_core.transforms.chunker.doc_chunk import DocChunk
from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer
from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
from docling_core.types.doc import DoclingDocument


DEFAULT_MAX_TOKENS = 6_000
MAX_EMBEDDING_INPUT_TOKENS = 8_192
TOKENIZER_MODEL = "google-bert/bert-base-uncased"


@dataclass(frozen=True)
class FilingMetadata:
    ticker: str
    filing_type: str
    fiscal_year: int | None
    accession_number: str


@dataclass(frozen=True)
class PreparedChunk:
    chunk_index: int
    chunk_text: str
    page_number: int | None
    section_title: str | None
    token_count: int
    metadata: dict[str, Any]


def convert_html_to_docling_document(
    source_path: Path,
    source_url: str | None = None,
) -> DoclingDocument:
    if not source_path.is_file():
        raise FileNotFoundError(f"HTML filing not found: {source_path}")

    if source_url is None:
        converter = DocumentConverter()
    else:
        converter = DocumentConverter(
            allowed_formats=[InputFormat.XML_XBRL],
            format_options={
                InputFormat.XML_XBRL: XBRLFormatOption(
                    backend_options=XBRLBackendOptions(
                        enable_remote_fetch=True,
                        source_uri=source_url,
                    )
                )
            },
        )

    result = converter.convert(str(source_path))
    if result.status is not ConversionStatus.SUCCESS:
        raise ValueError(
            f"Docling conversion failed for {source_path}: {result.status}"
        )
    return result.document


def create_hybrid_chunker(
    max_tokens: int = DEFAULT_MAX_TOKENS,
    tokenizer: BaseTokenizer | None = None,
) -> HybridChunker:
    if max_tokens <= 0 or max_tokens >= MAX_EMBEDDING_INPUT_TOKENS:
        raise ValueError(
            f"max_tokens must be between 1 and {MAX_EMBEDDING_INPUT_TOKENS - 1}"
        )

    if tokenizer is None:
        tokenizer = HuggingFaceTokenizer.from_pretrained(
            model_name=TOKENIZER_MODEL,
            max_tokens=max_tokens,
            model_max_length=MAX_EMBEDDING_INPUT_TOKENS,
        )
    return HybridChunker(tokenizer=tokenizer, merge_peers=True)


def map_chunk_metadata(
    chunk: DocChunk,
    filing: FilingMetadata,
) -> dict[str, Any]:
    page_numbers = sorted(
        {
            provenance.page_no
            for item in chunk.meta.doc_items
            for provenance in item.prov
        }
    )
    headings = list(chunk.meta.headings or [])
    labels = sorted({item.label.value for item in chunk.meta.doc_items})
    origin = chunk.meta.origin

    return {
        "ticker": filing.ticker,
        "filing_type": filing.filing_type,
        "fiscal_year": filing.fiscal_year,
        "accession_number": filing.accession_number,
        "page_numbers": page_numbers,
        "headings": headings,
        "doc_item_labels": labels,
        "source_filename": origin.filename if origin else None,
    }


def chunk_document(
    document: DoclingDocument,
    filing: FilingMetadata,
    chunker: HybridChunker,
) -> list[PreparedChunk]:
    prepared_chunks = []
    for chunk_index, chunk in enumerate(chunker.chunk(dl_doc=document)):
        chunk_text = chunker.contextualize(chunk=chunk)
        token_count = chunker.tokenizer.count_tokens(chunk_text)
        if token_count > chunker.tokenizer.get_max_tokens():
            raise ValueError(
                f"Docling chunk {chunk_index} has {token_count} tokens, "
                f"exceeding the configured limit of "
                f"{chunker.tokenizer.get_max_tokens()}"
            )

        metadata = map_chunk_metadata(chunk, filing)
        page_numbers = metadata["page_numbers"]
        headings = metadata["headings"]
        prepared_chunks.append(
            PreparedChunk(
                chunk_index=chunk_index,
                chunk_text=chunk_text,
                page_number=page_numbers[0] if page_numbers else None,
                section_title=headings[-1] if headings else None,
                token_count=token_count,
                metadata=metadata,
            )
        )

    return prepared_chunks
