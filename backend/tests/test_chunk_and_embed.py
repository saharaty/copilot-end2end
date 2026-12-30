import pytest

from ingest.chunk_and_embed import (
    PIPELINE_VERSION,
    build_parser,
    is_fully_ingested,
)


def test_parser_accepts_accession_and_ingestion_flags() -> None:
    args = build_parser().parse_args(
        [
            "--accession",
            "0000320193-24-000123",
            "--max-chunks",
            "12",
            "--dry-run",
            "--skip-existing",
        ]
    )

    assert args.accession == "0000320193-24-000123"
    assert args.max_chunks == 12
    assert args.dry_run
    assert args.skip_existing
    assert not args.force


def test_parser_requires_one_selection_and_force_overrides_skip_existing() -> None:
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args([])
    with pytest.raises(SystemExit):
        parser.parse_args(["--all", "--accession", "filing"])

    args = parser.parse_args(["--all", "--skip-existing", "--force"])
    assert args.all
    assert args.skip_existing
    assert args.force


def test_skip_existing_requires_complete_current_version_embeddings() -> None:
    metadata = {
        "ingestion": {
            "pipeline_version": PIPELINE_VERSION,
            "expected_chunk_count": 8,
        }
    }

    assert is_fully_ingested(metadata, chunk_count=8, embedded_chunk_count=8)
    assert not is_fully_ingested(metadata, chunk_count=7, embedded_chunk_count=7)
    assert not is_fully_ingested(metadata, chunk_count=8, embedded_chunk_count=0)
    assert not is_fully_ingested({}, chunk_count=8, embedded_chunk_count=8)
