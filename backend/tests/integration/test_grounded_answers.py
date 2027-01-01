import asyncio

import pytest

from app.chat.chat_orchestrator import generate_grounded_answer


@pytest.mark.integration
def test_client_brief_apple_revenue_mix_answer_cites_apple_filings() -> None:
    answer = asyncio.run(
        generate_grounded_answer(
            "Across Apple's 2021-2025 10-Ks, how did revenue mix across iPhone, "
            "Services, Mac, iPad, and Wearables change?",
            [],
        )
    )

    assert answer.refusal_reason is None
    assert answer.citations
    assert all(citation.passage.ticker == "AAPL" for citation in answer.citations)
    assert all(citation.passage.accession_number for citation in answer.citations)
    assert all(
        f"[{citation.citation_index}]" in answer.content
        for citation in answer.citations
    )


@pytest.mark.integration
def test_client_brief_genai_margin_question_refuses_unsupported_inference() -> None:
    answer = asyncio.run(
        generate_grounded_answer(
            "Do the SEC filings prove generative AI improved any company's margins?",
            [],
        )
    )

    assert answer.refusal_reason == "insufficient_evidence"
    assert answer.content == (
        "Not enough evidence in the available filings to answer that question "
        "(no matching filing passages found)."
    )
    assert answer.citations == ()
