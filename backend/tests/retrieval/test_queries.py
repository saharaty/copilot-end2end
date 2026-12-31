from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.config import settings
from app.retrieval.queries import full_text_search, semantic_search


def database_rows() -> tuple[SimpleNamespace, SimpleNamespace]:
    document_id = uuid4()
    chunk = SimpleNamespace(
        id=uuid4(),
        document_id=document_id,
        chunk_index=4,
        page_number=12,
        section_title="Products and Services Performance",
        chunk_text="iPhone, Mac and Services net sales",
        chunk_metadata={
            "ticker": "AAPL",
            "embedding_model": settings.google_embedding_model,
        },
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


def test_semantic_query_assembles_pgvector_cosine_search() -> None:
    session = Mock(spec=Session)
    chunk, document = database_rows()
    session.execute.return_value.all.return_value = [(chunk, document)]

    results = semantic_search(session, [0.0] * 1536, limit=7)

    statement = session.execute.call_args.args[0]
    compiled = statement.compile(dialect=postgresql.dialect())
    sql = str(compiled)
    assert "<=>" in sql
    assert "embedding IS NOT NULL" in sql
    assert "embedding_model" in compiled.params.values()
    assert results[0].rank == 1
    assert results[0].passage.chunk_text == chunk.chunk_text


def test_full_text_query_uses_postgres_websearch_and_rank() -> None:
    session = Mock(spec=Session)
    chunk, document = database_rows()
    session.execute.return_value.all.return_value = [(chunk, document)]

    results = full_text_search(session, "iPhone Mac Services revenue", limit=9)

    statement = session.execute.call_args.args[0]
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "websearch_to_tsquery" in sql
    assert "@@" in sql
    assert "ts_rank_cd" in sql
    assert statement._limit_clause.value == 9
    assert results[0].passage.accession_number == "0000320193-21-000105"
