from pathlib import Path

from pydantic_ai import Agent
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider

from app.assistant.deps import DocumentAgentDeps
from app.assistant.tools import read_chunk, read_surrounding_chunks, search_filings
from app.assistant.types import GroundedAnswer
from app.config import settings


_instructions = Path(__file__).with_name("instruction.md").read_text(
    encoding="utf-8"
)

document_agent: Agent[DocumentAgentDeps, GroundedAnswer] = Agent(
    GoogleModel(
        settings.google_chat_model,
        provider=GoogleProvider(
            api_key=settings.google_ai_studio_api_key.get_secret_value(),
        ),
    ),
    output_type=GroundedAnswer,
    deps_type=DocumentAgentDeps,
    instructions=_instructions,
    tools=[search_filings, read_chunk, read_surrounding_chunks],
)
