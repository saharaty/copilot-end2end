from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class GroundedClaim(BaseModel):
    text: str = Field(min_length=1)
    source_chunk_ids: list[UUID] = Field(min_length=1)


class GroundedAnswer(BaseModel):
    claims: list[GroundedClaim]
    refusal_reason: Literal["insufficient_evidence", "out_of_scope"] | None = None
