from pathlib import Path

from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from app.assistant.deps import DocumentAgentDeps
from app.assistant.tools import read_chunk, read_surrounding_chunks, search_filings
from app.assistant.types import GroundedAnswer
from app.config import settings


_instructions = Path(__file__).with_name("instruction.md").read_text(
    encoding="utf-8"
)

document_agent: Agent[DocumentAgentDeps, GroundedAnswer] = Agent(
    OpenAIChatModel(
        settings.openai_chat_model,
        provider=OpenAIProvider(api_key=settings.openai_api_key),
    ),
    output_type=GroundedAnswer,
    deps_type=DocumentAgentDeps,
    instructions=_instructions,
    tools=[search_filings, read_chunk, read_surrounding_chunks],
)
