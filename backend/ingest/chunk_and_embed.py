from __future__ import annotations

import argparse
from contextlib import nullcontext
from datetime import date
import json
from pathlib import Path
from typing import Any, Sequence

from google import genai
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.database.models import DocumentChunk, SourceDocument
from app.database.session import SessionLocal
from ingest.chunking import (
    FilingMetadata,
    PreparedChunk,
    chunk_document,
    convert_html_to_docling_document,
    create_hybrid_chunker,
)
from ingest.embeddings import embed_texts


BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR.parent / "data"
SOURCE_DIR = DATA_DIR / "downloads"
SOURCE_MANIFEST = SOURCE_DIR / "manifest.json"
PIPELINE_VERSION = "docling-hybrid-gemini-embedding-2-v3"

COMPANY_NAMES = {
    "AAPL": "Apple Inc.",
    "AMZN": "Amazon.com, Inc.",
    "GOOGL": "Alphabet Inc.",
    "MSFT": "Microsoft Corporation",
    "NVDA": "NVIDIA Corporation",
}


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Chunk SEC HTML filings with Docling and store Gemini embeddings."
    )
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument(
        "--accession",
        help="Ingest the filing with this SEC accession number.",
    )
    selection.add_argument(
        "--all",
        action="store_true",
        help="Ingest every filing listed in the download manifest.",
    )
    parser.add_argument(
        "--max-chunks",
        type=positive_int,
        help="Limit total chunks written across the selected filing(s).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Convert and chunk only; do not call Gemini or write to the database.",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Skip filings already fully ingested by this pipeline version.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Override --skip-existing and rebuild completed filings.",
    )
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def load_filings() -> list[dict[str, Any]]:
    manifest = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("filings"), list):
        raise ValueError(f"Invalid SEC download manifest: {SOURCE_MANIFEST}")
    return manifest["filings"]


def is_fully_ingested(
    document_metadata: dict[str, Any],
    chunk_count: int,
    embedded_chunk_count: int,
) -> bool:
    ingestion = document_metadata.get("ingestion")
    if not isinstance(ingestion, dict):
        return False
    expected_count = ingestion.get("expected_chunk_count")
    return (
        ingestion.get("pipeline_version") == PIPELINE_VERSION
        and isinstance(expected_count, int)
        and expected_count > 0
        and chunk_count == expected_count
        and embedded_chunk_count == expected_count
    )


def existing_document_is_complete(session: Session, accession_number: str) -> bool:
    with session.begin():
        existing = session.execute(
            select(SourceDocument.id, SourceDocument.document_metadata).where(
                SourceDocument.accession_number == accession_number
            )
        ).one_or_none()
        if existing is None:
            return False

        document_id, document_metadata = existing
        chunk_count, embedded_chunk_count = session.execute(
            select(
                func.count(DocumentChunk.id),
                func.count(DocumentChunk.embedding),
            ).where(DocumentChunk.document_id == document_id)
        ).one()
        return is_fully_ingested(
            document_metadata,
            chunk_count,
            embedded_chunk_count,
        )


def source_path_for(record: dict[str, Any]) -> Path:
    local_path = record.get("local_path")
    if not isinstance(local_path, str):
        raise ValueError("SEC manifest filing is missing local_path")
    relative_path = Path(local_path)
    root = SOURCE_DIR.resolve()
    source_path = (root / relative_path).resolve()
    if relative_path.is_absolute() or not source_path.is_relative_to(root):
        raise ValueError(f"SEC manifest path is outside downloads: {local_path}")
    return source_path


def filing_metadata_for(record: dict[str, Any]) -> FilingMetadata:
    report_date = record.get("report_date")
    return FilingMetadata(
        ticker=record["ticker"],
        filing_type=record["form"],
        fiscal_year=date.fromisoformat(report_date).year if report_date else None,
        accession_number=record["accession_number"],
    )


def document_values(
    record: dict[str, Any],
    markdown: str,
    expected_chunk_count: int,
    stored_chunk_count: int,
) -> dict[str, Any]:
    report_date = record.get("report_date")
    ticker = record["ticker"]
    return {
        "ticker": ticker,
        "company_name": COMPANY_NAMES.get(ticker, ticker),
        "cik": record.get("cik"),
        "filing_type": record["form"],
        "filing_date": date.fromisoformat(record["filing_date"]),
        "fiscal_year": date.fromisoformat(report_date).year if report_date else None,
        "accession_number": record["accession_number"],
        "source_url": record["source_url"],
        "content_markdown": markdown,
        "metadata": {
            "primary_document": record.get("primary_document"),
            "report_date": report_date,
            "source_path": record["local_path"],
            "ingestion": {
                "pipeline_version": PIPELINE_VERSION,
                "expected_chunk_count": expected_chunk_count,
                "stored_chunk_count": stored_chunk_count,
            },
        },
    }


def write_filing(
    session: Session,
    record: dict[str, Any],
    markdown: str,
    chunks: list[PreparedChunk],
    embeddings: list[list[float]],
    expected_chunk_count: int,
) -> None:
    values = document_values(
        record,
        markdown,
        expected_chunk_count=expected_chunk_count,
        stored_chunk_count=len(chunks),
    )
    statement = (
        insert(SourceDocument)
        .values(values)
        .on_conflict_do_update(
            index_elements=["accession_number"],
            set_={
                key: value
                for key, value in values.items()
                if key != "accession_number"
            },
        )
        .returning(SourceDocument.id)
    )

    with session.begin():
        document_id = session.execute(statement).scalar_one()
        session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
        )
        session.add_all(
            [
                DocumentChunk(
                    document_id=document_id,
                    chunk_index=chunk.chunk_index,
                    page_number=chunk.page_number,
                    section_title=chunk.section_title,
                    chunk_text=chunk.chunk_text,
                    token_count=chunk.token_count,
                    embedding=embedding,
                    chunk_metadata={
                        **chunk.metadata,
                        "embedding_model": settings.google_embedding_model,
                    },
                )
                for chunk, embedding in zip(chunks, embeddings, strict=True)
            ]
        )


def ingest(args: argparse.Namespace) -> None:
    filings = load_filings()
    if args.accession:
        filings = [
            record
            for record in filings
            if record.get("accession_number") == args.accession
        ]
        if not filings:
            raise ValueError(f"Accession not found in SEC manifest: {args.accession}")

    chunker = create_hybrid_chunker()
    client_context = (
        nullcontext(None)
        if args.dry_run
        else genai.Client(
            api_key=settings.google_ai_studio_api_key.get_secret_value(),
        )
    )
    processed_filings = 0
    processed_chunks = 0
    remaining_chunks = args.max_chunks

    with client_context as client, SessionLocal() as session:
        for record in filings:
            accession_number = record["accession_number"]
            if (
                args.skip_existing
                and not args.force
                and existing_document_is_complete(
                    session,
                    accession_number,
                )
            ):
                print(f"Skipped complete filing: {accession_number}")
                continue
            if remaining_chunks == 0:
                break

            source_url = record.get("source_url")
            if not isinstance(source_url, str):
                raise ValueError(
                    f"SEC manifest filing is missing source_url: {accession_number}"
                )
            document = convert_html_to_docling_document(
                source_path_for(record),
                source_url,
            )
            markdown = document.export_to_markdown(compact_tables=True)
            chunks = chunk_document(
                document,
                filing_metadata_for(record),
                chunker,
            )
            if not chunks or not markdown.strip():
                raise ValueError(
                    f"Docling produced no content for filing: {accession_number}"
                )

            expected_chunk_count = len(chunks)
            if remaining_chunks is not None:
                chunks = chunks[:remaining_chunks]
                remaining_chunks -= len(chunks)
            if not chunks:
                break

            if args.dry_run:
                print(
                    f"Would ingest {accession_number}: "
                    f"{len(chunks)}/{expected_chunk_count} chunks"
                )
            else:
                embeddings = embed_texts(
                    client,
                    [chunk.chunk_text for chunk in chunks],
                    token_counts=[chunk.token_count for chunk in chunks],
                )
                write_filing(
                    session,
                    record,
                    markdown,
                    chunks,
                    embeddings,
                    expected_chunk_count,
                )
                print(f"Ingested {accession_number}: {len(chunks)} chunks")

            processed_filings += 1
            processed_chunks += len(chunks)

    mode = "Would process" if args.dry_run else "Processed"
    print(f"{mode} {processed_filings} filings and {processed_chunks} chunks")


def main(argv: Sequence[str] | None = None) -> int:
    ingest(parse_args(argv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
