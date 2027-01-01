from datetime import date
from uuid import uuid4

import pytest

from app.assistant.types import GroundedAnswer, GroundedClaim
from app.grounding.validator import (
    GroundingViolation,
    validate_grounded_answer,
)
from app.retrieval.types import Passage


def passage() -> Passage:
    return Passage(
        chunk_id=uuid4(),
        document_id=uuid4(),
        chunk_index=3,
        page_number=12,
        section_title="Revenue",
        chunk_text="Services net sales increased.",
        chunk_metadata={},
        ticker="AAPL",
        company_name="Apple Inc.",
        filing_type="10-K",
        filing_date=date(2021, 10, 29),
        fiscal_year=2021,
        accession_number="0000320193-21-000105",
        source_url="https://www.sec.gov/Archives/edgar/data/example",
    )


def test_validator_adds_stable_markers_and_returns_filing_citations():
    source = passage()
    answer = GroundedAnswer(
        claims=[
            GroundedClaim(
                text="Services net sales increased.",
                source_chunk_ids=[source.chunk_id],
            ),
            GroundedClaim(
                text="The filing identifies this as revenue growth.",
                source_chunk_ids=[source.chunk_id],
            ),
        ]
    )

    validated = validate_grounded_answer(answer, {source.chunk_id: source})

    assert validated.content == (
        "Services net sales increased. [1]\n\n"
        "The filing identifies this as revenue growth. [1]"
    )
    assert len(validated.citations) == 1
    assert validated.citations[0].passage == source
    assert validated.citations[0].citation_index == 1


def test_validator_rejects_unretrieved_source_and_model_made_markers():
    source = passage()

    with pytest.raises(GroundingViolation, match="not retrieved"):
        validate_grounded_answer(
            GroundedAnswer(
                claims=[
                    GroundedClaim(
                        text="A claim.",
                        source_chunk_ids=[uuid4()],
                    )
                ]
            ),
            {source.chunk_id: source},
        )

    with pytest.raises(GroundingViolation, match="markers"):
        validate_grounded_answer(
            GroundedAnswer(
                claims=[
                    GroundedClaim(
                        text="A claim [1].",
                        source_chunk_ids=[source.chunk_id],
                    )
                ]
            ),
            {source.chunk_id: source},
        )


def test_validator_refuses_empty_or_unlinked_answers():
    with pytest.raises(GroundingViolation, match="No filing evidence"):
        validate_grounded_answer(
            GroundedAnswer(claims=[GroundedClaim(text="Claim.", source_chunk_ids=[uuid4()])]),
            {},
        )

    refusal = validate_grounded_answer(
        GroundedAnswer(claims=[], refusal_reason="insufficient_evidence"),
        {},
    )
    assert refusal.content == (
        "Not enough evidence in the available filings to answer that question "
        "(no matching filing passages found)."
    )
    assert refusal.citations == ()

    source = passage()
    retrieved_refusal = validate_grounded_answer(
        GroundedAnswer(claims=[], refusal_reason="insufficient_evidence"),
        {source.chunk_id: source},
    )
    assert retrieved_refusal.content == (
        "Not enough evidence in the available filings to answer that question."
    )
    assert retrieved_refusal.citations == ()

    with pytest.raises(GroundingViolation, match="must not include"):
        validate_grounded_answer(
            GroundedAnswer(
                claims=[
                    GroundedClaim(
                        text="Unsupported claim.",
                        source_chunk_ids=[uuid4()],
                    )
                ],
                refusal_reason="insufficient_evidence",
            ),
            {},
        )


def test_out_of_scope_refusal_is_fixed_and_uncited():
    validated = validate_grounded_answer(
        GroundedAnswer(claims=[], refusal_reason="out_of_scope"),
        {},
    )

    assert "can't provide stock picks" in validated.content
    assert validated.citations == ()
