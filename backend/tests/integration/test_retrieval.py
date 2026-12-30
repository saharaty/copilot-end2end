import pytest

from app.database.session import SessionLocal
from app.retrieval.queries import full_text_search


@pytest.mark.integration
def test_client_brief_apple_revenue_mix_query_returns_filing_passage() -> None:
    query = "iPhone Mac Services net sales category"
    with SessionLocal() as session:
        results = full_text_search(session, query, limit=20)

    assert any(
        result.passage.accession_number == "0000320193-21-000105"
        and "191,973" in result.passage.chunk_text
        and "68,425" in result.passage.chunk_text
        for result in results
    )
