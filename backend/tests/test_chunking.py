from pathlib import Path
from unittest.mock import patch

from docling_core.transforms.chunker.doc_chunk import DocChunk, DocMeta
from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer
from docling_core.types.doc import DocItem, DocItemLabel, ProvenanceItem
from docling_core.types.doc.base import BoundingBox

from ingest.chunking import (
    DEFAULT_MAX_TOKENS,
    MAX_EMBEDDING_INPUT_TOKENS,
    FilingMetadata,
    chunk_document,
    convert_html_to_docling_document,
    create_hybrid_chunker,
    map_chunk_metadata,
)


class WhitespaceTokenizer(BaseTokenizer):
    max_tokens: int

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def get_max_tokens(self) -> int:
        return self.max_tokens

    def get_tokenizer(self):
        return self.count_tokens


def test_default_chunker_uses_public_tokenizer_model() -> None:
    tokenizer = WhitespaceTokenizer(max_tokens=DEFAULT_MAX_TOKENS)
    with patch(
        "ingest.chunking.HuggingFaceTokenizer.from_pretrained",
        return_value=tokenizer,
    ) as load_tokenizer:
        create_hybrid_chunker()

    load_tokenizer.assert_called_once_with(
        model_name="google-bert/bert-base-uncased",
        max_tokens=DEFAULT_MAX_TOKENS,
        model_max_length=MAX_EMBEDDING_INPUT_TOKENS,
    )


def test_converts_local_html_and_chunks_with_model_tokenizer(tmp_path: Path) -> None:
    source = tmp_path / "filing.html"
    source.write_text(
        "<html><body><h1>Revenue</h1><p>Apple revenue increased.</p></body></html>",
        encoding="utf-8",
    )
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

    document = convert_html_to_docling_document(source)
    chunks = chunk_document(document, filing, chunker)

    assert chunks
    assert "Apple revenue increased." in chunks[0].chunk_text
    assert chunks[0].token_count <= 128
    assert chunks[0].metadata["ticker"] == "AAPL"
    assert chunks[0].metadata["filing_type"] == "10-K"
    assert chunks[0].metadata["fiscal_year"] == 2024


def test_maps_docling_heading_and_page_provenance() -> None:
    item = DocItem(
        self_ref="#/texts/0",
        label=DocItemLabel.TEXT,
        prov=[
            ProvenanceItem(
                page_no=7,
                bbox=BoundingBox(l=0, t=0, r=10, b=10),
                charspan=(0, 10),
            )
        ],
    )
    chunk = DocChunk(
        text="Revenue discussion",
        meta=DocMeta(
            doc_items=[item],
            headings=["Part II", "Revenue"],
        ),
    )
    filing = FilingMetadata(
        ticker="AAPL",
        filing_type="10-K",
        fiscal_year=2024,
        accession_number="0000320193-24-000123",
    )

    metadata = map_chunk_metadata(chunk, filing)

    assert metadata["ticker"] == "AAPL"
    assert metadata["accession_number"] == "0000320193-24-000123"
    assert metadata["page_numbers"] == [7]
    assert metadata["headings"] == ["Part II", "Revenue"]
    assert metadata["doc_item_labels"] == ["text"]
