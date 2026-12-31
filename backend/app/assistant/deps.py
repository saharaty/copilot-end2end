from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from uuid import UUID

from google.genai import Client
from sqlalchemy.orm import Session

from app.retrieval.types import Passage


@dataclass(slots=True)
class DocumentAgentDeps:
    google_client: Client
    session_factory: Callable[[], Session]
    retrieved_passages: dict[UUID, Passage] = field(default_factory=dict)
