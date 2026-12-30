from datetime import date
from uuid import uuid4

from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.types import Passage, RankedPassage


def passage(chunk_index: int) -> Passage:
    return Passage(
        chunk_id=uuid4(),
        document_id=uuid4(),
        chunk_index=chunk_index,
        page_number=None,
        section_title=None,
        chunk_text=f"Passage {chunk_index}",
        chunk_metadata={},
        ticker="AAPL",
        company_name="Apple Inc.",
        filing_type="10-K",
        filing_date=date(2021, 10, 29),
        fiscal_year=2021,
        accession_number="0000320193-21-000105",
        source_url="https://www.sec.gov/",
    )


def test_rrf_boosts_passages_present_in_both_ranked_lists() -> None:
    shared = passage(0)
    semantic_only = passage(1)
    lexical_only = passage(2)

    fused = reciprocal_rank_fusion(
        [
            RankedPassage(shared, rank=1),
            RankedPassage(semantic_only, rank=2),
        ],
        [
            RankedPassage(lexical_only, rank=1),
            RankedPassage(shared, rank=2),
        ],
        k=60,
    )

    assert [item.passage.chunk_id for item in fused] == [
        shared.chunk_id,
        lexical_only.chunk_id,
        semantic_only.chunk_id,
    ]
    assert fused[0].semantic_rank == 1
    assert fused[0].lexical_rank == 2
    assert fused[0].score == (1 / 61) + (1 / 62)


def test_rrf_limits_results_and_ignores_duplicate_in_one_list() -> None:
    first = passage(0)
    second = passage(1)

    fused = reciprocal_rank_fusion(
        [
            RankedPassage(first, rank=1),
            RankedPassage(first, rank=2),
            RankedPassage(second, rank=3),
        ],
        [],
        limit=1,
    )

    assert len(fused) == 1
    assert fused[0].passage.chunk_id == first.chunk_id
    assert fused[0].score == 1 / 61
