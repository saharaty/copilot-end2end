from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from sqlalchemy.orm import Session

from app.retrieval.retriever import retrieve_passages
from app.retrieval.types import Passage, RankedPassage


def test_retriever_uses_keyword_query_for_full_text_search(monkeypatch) -> None:
    session = Mock(spec=Session)
    full_text_search = Mock(return_value=[])
    monkeypatch.setattr(
        "app.retrieval.retriever.semantic_search",
        lambda *_args, **_kwargs: [],
    )
    monkeypatch.setattr(
        "app.retrieval.retriever.full_text_search",
        full_text_search,
    )

    retrieve_passages(
        session,
        "What were Apple's Services sales?",
        [0.0] * 1536,
        keyword_query="Apple Services sales",
    )

    assert full_text_search.call_args.args == (session, "Apple Services sales")


def test_retriever_attaches_adjacent_chunks(monkeypatch) -> None:
    document_id = uuid4()
    seed = Passage(
        chunk_id=uuid4(),
        document_id=document_id,
        chunk_index=2,
        page_number=4,
        section_title="Revenue",
        chunk_text="Revenue passage",
        chunk_metadata={},
        ticker="AAPL",
        company_name="Apple Inc.",
        filing_type="10-K",
        filing_date=date(2021, 10, 29),
        fiscal_year=2021,
        accession_number="0000320193-21-000105",
        source_url="https://www.sec.gov/",
    )

    def row(index: int) -> tuple[SimpleNamespace, SimpleNamespace]:
        chunk = SimpleNamespace(
            id=uuid4(),
            document_id=document_id,
            chunk_index=index,
            page_number=4,
            section_title="Revenue",
            chunk_text=f"Neighbor {index}",
            chunk_metadata={},
        )
        document = SimpleNamespace(
            id=document_id,
            ticker="AAPL",
            company_name="Apple Inc.",
            filing_type="10-K",
            filing_date=date(2021, 10, 29),
            fiscal_year=2021,
            accession_number="0000320193-21-000105",
            source_url="https://www.sec.gov/",
        )
        return chunk, document

    monkeypatch.setattr(
        "app.retrieval.retriever.semantic_search",
        lambda *_args, **_kwargs: [RankedPassage(seed, rank=1)],
    )
    monkeypatch.setattr(
        "app.retrieval.retriever.full_text_search",
        lambda *_args, **_kwargs: [],
    )
    session = Mock(spec=Session)
    session.execute.return_value.all.return_value = [row(1), row(3)]

    results = retrieve_passages(
        session,
        "Apple revenue",
        [0.0] * 1536,
        neighbor_count=1,
    )

    assert [neighbor.chunk_index for neighbor in results[0].neighbors] == [1, 3]
