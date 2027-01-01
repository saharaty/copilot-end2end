from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from app.assistant.types import GroundedAnswer
from app.retrieval.types import Passage

_CITATION_MARKER = re.compile(r"\[\d+\]")


class GroundingViolation(ValueError):
    """Raised when an answer cites unavailable evidence or omits citations."""


@dataclass(frozen=True, slots=True)
class GroundedCitation:
    citation_index: int
    passage: Passage


@dataclass(frozen=True, slots=True)
class ValidatedAnswer:
    content: str
    citations: tuple[GroundedCitation, ...]
    refusal_reason: str | None


def validate_grounded_answer(
    answer: GroundedAnswer,
    retrieved_passages: dict[UUID, Passage],
) -> ValidatedAnswer:
    if answer.refusal_reason is not None:
        if answer.claims:
            raise GroundingViolation("A refusal must not include factual claims")
        return ValidatedAnswer(
            content=_refusal_text(
                answer.refusal_reason,
                has_retrieved_passages=bool(retrieved_passages),
            ),
            citations=(),
            refusal_reason=answer.refusal_reason,
        )

    if not answer.claims:
        raise GroundingViolation("A non-refusal answer must contain claims")
    if not retrieved_passages:
        raise GroundingViolation("No filing evidence was retrieved")

    citation_indices: dict[UUID, int] = {}
    citations: list[GroundedCitation] = []
    rendered_claims: list[str] = []
    for claim in answer.claims:
        text = claim.text.strip()
        if not text:
            raise GroundingViolation("Claims must not be empty")
        if _CITATION_MARKER.search(text):
            raise GroundingViolation("Citation markers must come from the validator")
        if not claim.source_chunk_ids:
            raise GroundingViolation("Every claim must cite retrieved evidence")

        used_indices: list[int] = []
        for chunk_id in dict.fromkeys(claim.source_chunk_ids):
            passage = retrieved_passages.get(chunk_id)
            if passage is None or passage.chunk_id != chunk_id:
                raise GroundingViolation(
                    f"Claim cites a chunk that was not retrieved: {chunk_id}"
                )
            if chunk_id not in citation_indices:
                citation_indices[chunk_id] = len(citations) + 1
                citations.append(
                    GroundedCitation(
                        citation_index=citation_indices[chunk_id],
                        passage=passage,
                    )
                )
            used_indices.append(citation_indices[chunk_id])
        rendered_claims.append(
            f"{text} " + "".join(f"[{index}]" for index in used_indices)
        )

    return ValidatedAnswer(
        content="\n\n".join(rendered_claims),
        citations=tuple(citations),
        refusal_reason=None,
    )


def _refusal_text(reason: str, *, has_retrieved_passages: bool = False) -> str:
    if reason == "out_of_scope":
        return (
            "I can summarize filing evidence, but I can't provide stock picks "
            "or trading recommendations."
        )
    if has_retrieved_passages:
        return "Not enough evidence in the available filings to answer that question."
    return (
        "Not enough evidence in the available filings to answer that question "
        "(no matching filing passages found)."
    )
