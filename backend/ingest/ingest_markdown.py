from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path

from openai import OpenAI
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.database.models import DocumentChunk, SourceDocument
from app.database.session import SessionLocal
from ingest.markdown_ingestion import chunk_markdown, read_markdown


BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR.parent / "data"
MARKDOWN_MANIFEST = DATA_DIR / "markdown" / "manifest.json"
MARKDOWN_DIR = DATA_DIR / "markdown"

COMPANY_NAMES = {
    "AAPL": "Apple Inc.",
    "AMZN": "Amazon.com, Inc.",
    "GOOGL": "Alphabet Inc.",
    "MSFT": "Microsoft Corporation",
    "NVDA": "NVIDIA Corporation",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingest SEC Markdown filings into Supabase/Postgres.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and chunk the corpus without writing or calling OpenAI.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Number of chunk embeddings to request per OpenAI call.",
    )
    parser.add_argument(
        "--skip-embeddings",
        action="store_true",
        help="Store source documents and chunks without OpenAI embedding vectors.",
    )
    return parser.parse_args()


def load_manifest() -> list[dict]:
    manifest = json.loads(MARKDOWN_MANIFEST.read_text(encoding="utf-8"))
    filings = manifest.get("filings")
    if not isinstance(filings, list):
        raise ValueError(f"Invalid Markdown manifest: {MARKDOWN_MANIFEST}")
    return filings


def embed_chunks(client: OpenAI, texts: list[str], batch_size: int) -> list[list[float]]:
    embeddings: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        response = client.embeddings.create(
            model=settings.openai_embedding_model,
            input=texts[start:start + batch_size],
            dimensions=settings.openai_embedding_dimensions,
        )
        embeddings.extend(item.embedding for item in sorted(response.data, key=lambda item: item.index))
    return embeddings


def ingest(dry_run: bool, batch_size: int, skip_embeddings: bool) -> None:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    filings = load_manifest()
    prepared: list[tuple[dict, str, list]] = []
    for record in filings:
        local_path = record["local_path"]
        markdown_path = MARKDOWN_DIR / local_path
        if not markdown_path.is_file():
            raise FileNotFoundError(f"Missing Markdown filing: {markdown_path}")
        markdown = read_markdown(markdown_path)
        chunks = chunk_markdown(markdown)
        prepared.append((record, markdown, chunks))

    chunk_count = sum(len(chunks) for _, _, chunks in prepared)
    print(
        f"Prepared {len(prepared)} filings and {chunk_count} chunks"
        + (" (dry run)" if dry_run else "")
    )
    if dry_run:
        return

    client = None if skip_embeddings else OpenAI(api_key=settings.openai_api_key)
    with SessionLocal() as session:
        for record, markdown, chunks in prepared:
            ticker = record["ticker"]
            report_date = record.get("report_date")
            fiscal_year = date.fromisoformat(report_date).year if report_date else None

            document_values = {
                "ticker": ticker,
                "company_name": COMPANY_NAMES.get(ticker, ticker),
                "cik": record.get("cik"),
                "filing_type": record["form"],
                "filing_date": date.fromisoformat(record["filing_date"]),
                "fiscal_year": fiscal_year,
                "accession_number": record["accession_number"],
                "source_url": record["source_url"],
                "content_markdown": markdown,
                "metadata": {
                    "primary_document": record.get("primary_document"),
                    "report_date": report_date,
                    "source_path": record.get("source_path"),
                    "status": record.get("status"),
                },
            }

            statement = (
                insert(SourceDocument)
                .values(document_values)
                .on_conflict_do_update(
                    index_elements=["accession_number"],
                    set_={
                        key: value
                        for key, value in document_values.items()
                        if key != "accession_number"
                    },
                )
                .returning(SourceDocument.id)
            )
            document_id = session.execute(statement).scalar_one()

            session.execute(
                delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
            )

            embeddings = (
                [None] * len(chunks)
                if skip_embeddings
                else embed_chunks(
                    client,
                    [chunk.chunk_text for chunk in chunks],
                    batch_size,
                )
            )
            session.add_all(
                [
                    DocumentChunk(
                        document_id=document_id,
                        chunk_index=chunk.chunk_index,
                        chunk_text=chunk.chunk_text,
                        start_offset=chunk.start_offset,
                        end_offset=chunk.end_offset,
                        token_count=chunk.token_count,
                        section_title=chunk.section_title,
                        embedding=embedding,
                        chunk_metadata={
                            "ticker": ticker,
                            "accession_number": record["accession_number"],
                        },
                    )
                    for chunk, embedding in zip(chunks, embeddings, strict=True)
                ]
            )
            session.commit()
            print(f"Ingested {ticker} {record['filing_date']}: {len(chunks)} chunks")


def main() -> int:
    args = parse_args()
    ingest(
        dry_run=args.dry_run,
        batch_size=args.batch_size,
        skip_embeddings=args.skip_embeddings,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
