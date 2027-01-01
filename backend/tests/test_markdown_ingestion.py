from ingest.markdown_ingestion import chunk_markdown


def test_chunk_markdown_preserves_offsets_and_content() -> None:
    markdown = "# Heading\n\n" + ("paragraph text " * 400)

    chunks = chunk_markdown(markdown, chunk_size=1_000, overlap=100)

    assert chunks
    assert chunks[0].section_title == "Heading"
    assert chunks[0].start_offset == 0
    assert "".join(chunks[0].chunk_text[:1]) == "#"
    for chunk in chunks:
        assert chunk.start_offset >= 0
        assert chunk.end_offset >= chunk.start_offset
        assert chunk.token_count > 0


def test_chunk_markdown_does_not_split_a_table() -> None:
    markdown = (
        "# Financials\n\n"
        "| Metric | 2024 | 2023 |\n"
        "| --- | ---: | ---: |\n"
        "| Revenue | 100 | 90 |\n"
        "| Profit | 20 | 18 |\n\n"
        "The table summarizes annual results."
    )

    chunks = chunk_markdown(markdown, chunk_size=55, overlap=10)

    table_text = "| Metric | 2024 | 2023 |\n| --- | ---: | ---: |"
    assert any(table_text in chunk.chunk_text for chunk in chunks)
    assert all(
        not (
            chunk.chunk_text.startswith("|")
            and not chunk.chunk_text.rstrip().endswith("|")
        )
        for chunk in chunks
    )
