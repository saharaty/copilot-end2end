from pathlib import Path

from docling.document_converter import DocumentConverter
from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer

from ingest.chunking import (
    FilingMetadata,
    chunk_document,
    create_hybrid_chunker,
)


class WhitespaceTokenizer(BaseTokenizer):
    max_tokens: int

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def get_max_tokens(self) -> int:
        return self.max_tokens

    def get_tokenizer(self):
        return self.count_tokens


def test_hybrid_chunking_respects_sections_and_model_token_limit(
    tmp_path: Path,
) -> None:
    source = tmp_path / "filing.md"
    source.write_text(
        "# Annual Filing\n\n"
        "## Revenue\n\n"
        + ("Apple reported net sales and service revenue. " * 100)
        + "\n\n## Risks\n\n"
        + ("Supply chain risks may affect business operations. " * 100),
        encoding="utf-8",
    )
    document = DocumentConverter().convert(source=str(source)).document
    chunker = create_hybrid_chunker(
        max_tokens=64,
        tokenizer=WhitespaceTokenizer(max_tokens=64),
    )
    filing = FilingMetadata(
        ticker="AAPL",
        filing_type="10-K",
        fiscal_year=2024,
        accession_number="0000320193-24-000123",
    )

    chunks = chunk_document(document, filing, chunker)

    assert len(chunks) > 2
    assert all(chunk.token_count <= 64 for chunk in chunks)
    assert all(
        chunker.tokenizer.count_tokens(chunk.chunk_text) == chunk.token_count
        for chunk in chunks
    )
    assert {chunk.section_title for chunk in chunks} == {"Revenue", "Risks"}
    assert all(chunk.metadata["headings"][0] == "Annual Filing" for chunk in chunks)


def test_chunk_metadata_contains_filing_context_and_hierarchical_headings(
    tmp_path: Path,
) -> None:
    source = tmp_path / "filing.md"
    source.write_text(
        "# Annual Filing\n\n## Revenue\n\n"
        "The company reported revenue of $100 million.\n",
        encoding="utf-8",
    )
    document = DocumentConverter().convert(source=str(source)).document
    filing = FilingMetadata(
        ticker="AAPL",
        filing_type="10-K",
        fiscal_year=2024,
        accession_number="0000320193-24-000123",
    )
    chunker = create_hybrid_chunker(
        max_tokens=128,
        tokenizer=WhitespaceTokenizer(max_tokens=128),
    )

    chunks = chunk_document(document, filing, chunker)

    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.section_title == "Revenue"
    assert chunk.metadata["headings"] == ["Annual Filing", "Revenue"]
    assert chunk.metadata["ticker"] == "AAPL"
    assert chunk.metadata["filing_type"] == "10-K"
    assert chunk.metadata["fiscal_year"] == 2024
    assert chunk.metadata["accession_number"] == "0000320193-24-000123"
    assert chunk.metadata["page_numbers"] == []
