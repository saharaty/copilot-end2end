from __future__ import annotations

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from docling.datamodel.backend_options import XBRLBackendOptions
from docling.datamodel.base_models import ConversionStatus, InputFormat
from docling.document_converter import DocumentConverter, XBRLFormatOption


DATA_DIR = Path(__file__).resolve().parent
SOURCE_DIR = DATA_DIR / "downloads"
OUTPUT_DIR = DATA_DIR / "markdown"
SOURCE_MANIFEST = SOURCE_DIR / "manifest.json"
OUTPUT_MANIFEST = OUTPUT_DIR / "manifest.json"

YEAR_PATTERN = re.compile(r"^(?:19|20)\d{2}$")
ITEM_PATTERN = re.compile(r"^Item\s+\d+[A-Z]?\.$", re.IGNORECASE)
PART_PATTERN = re.compile(r"^Part\s+(I|II|III|IV)$", re.IGNORECASE)


def find_htm_files(source_dir: Path) -> list[Path]:
    return sorted(
        (
            path
            for path in source_dir.rglob("*")
            if path.is_file() and path.suffix.casefold() == ".htm"
        ),
        key=lambda path: path.as_posix(),
    )


def load_source_records() -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    manifest = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(
        manifest.get("filings"), list
    ):
        raise ValueError(f"Invalid download manifest: {SOURCE_MANIFEST}")

    records: dict[str, dict[str, Any]] = {}
    for record in manifest["filings"]:
        if not isinstance(record, dict) or not isinstance(
            record.get("local_path"), str
        ):
            raise ValueError(f"Invalid filing entry in {SOURCE_MANIFEST}")
        records[Path(record["local_path"]).as_posix()] = record

    return manifest, records


def is_running_header(table_data: Any) -> bool:
    texts = {
        cell.text.strip().casefold()
        for cell in table_data.table_cells
        if cell.text.strip()
    }
    return (
        "table of contents" in texts
        and len(texts) <= 2
        and table_data.num_rows <= 3
    )


def year_column_groups(table_data: Any) -> list[tuple[int, int]] | None:
    year_cells_by_row: dict[int, list[Any]] = {}
    for cell in table_data.table_cells:
        if cell.col_span > 1 and YEAR_PATTERN.fullmatch(cell.text.strip()):
            year_cells_by_row.setdefault(cell.start_row_offset_idx, []).append(cell)

    for year_cells in year_cells_by_row.values():
        spans = {cell.col_span for cell in year_cells}
        starts = sorted({cell.start_col_offset_idx for cell in year_cells})
        if len(starts) < 2 or len(spans) != 1 or starts[0] == 0:
            continue

        span = next(iter(spans))
        end = max(cell.end_col_offset_idx for cell in year_cells)
        if any((start - starts[0]) % span for start in starts):
            continue
        if end > table_data.num_cols:
            continue

        groups = [(0, starts[0])]
        groups.extend(
            (start, min(start + span, table_data.num_cols))
            for start in range(starts[0], end, span)
        )
        if end < table_data.num_cols:
            groups.append((end, table_data.num_cols))
        return groups

    return None


def wide_header_column_groups(table_data: Any) -> list[tuple[int, int]] | None:
    if table_data.num_cols < 12:
        return None

    currency_columns = {
        cell.start_col_offset_idx
        for cell in table_data.table_cells
        if cell.text.strip() in {"$", "€", "£"}
    }

    for row_index in range(min(table_data.num_rows, 5)):
        header_cells = [
            cell
            for cell in table_data.table_cells
            if cell.start_row_offset_idx == row_index and cell.text.strip()
        ]
        if len(header_cells) < 4:
            continue

        starts = sorted(
            {
                max(
                    0,
                    cell.start_col_offset_idx
                    - int(cell.start_col_offset_idx - 1 in currency_columns),
                )
                for cell in header_cells
            }
        )
        if len(starts) < 4:
            continue

        boundaries = [0, *(start for start in starts if start > 0)]
        boundaries = list(dict.fromkeys(boundaries))
        boundaries.append(table_data.num_cols)
        if len(boundaries) < 5:
            continue

        return list(zip(boundaries, boundaries[1:]))

    return None


def format_contents_table(rows: list[list[str]]) -> list[str] | None:
    item_rows = [row for row in rows if row and ITEM_PATTERN.fullmatch(row[0])]
    if len(item_rows) < 3 or not any(
        row and PART_PATTERN.fullmatch(row[0]) for row in rows
    ):
        return None

    contents = ["## Contents", ""]
    for row in rows:
        if not row:
            continue

        part = PART_PATTERN.fullmatch(row[0])
        if part:
            if contents[-1] != "":
                contents.append("")
            contents.extend((f"### Part {part.group(1).upper()}", ""))
            continue

        if not ITEM_PATTERN.fullmatch(row[0]):
            continue

        cells = [cell.strip() for cell in row[1:] if cell.strip()]
        page = cells[-1] if cells and cells[-1].isdigit() else None
        if page:
            cells.pop()
        title = " ".join(cells)
        page_label = f" (p. {page})" if page else ""
        contents.append(f"- **{row[0]}** {title}{page_label}".rstrip())

    return contents


def cell_text(cells: list[Any], start: int, end: int) -> str:
    values: list[str] = []
    for cell in sorted(cells, key=lambda item: item.start_col_offset_idx):
        if not start <= cell.start_col_offset_idx < end:
            continue
        text = " ".join(cell.text.split())
        if text and text not in values:
            values.append(text)
    rendered = ""
    for value in values:
        if value in {")", "]", ",", ".", ";", "%"} or value.startswith(")"):
            rendered += value
        elif rendered.endswith(("(", "[")):
            rendered += value
        else:
            rendered += f" {value}" if rendered else value
    return rendered


def rows_for_groups(
    table_data: Any,
    groups: list[tuple[int, int]],
) -> list[list[str]]:
    cells_by_row: dict[int, list[Any]] = {}
    for cell in table_data.table_cells:
        if cell.text.strip():
            cells_by_row.setdefault(cell.start_row_offset_idx, []).append(cell)

    rows = []
    for row_index in range(table_data.num_rows):
        cells = cells_by_row.get(row_index, [])
        row = [cell_text(cells, start, end) for start, end in groups]
        if any(row):
            rows.append(row)
    return rows


def sparse_table_rows(table_data: Any) -> list[list[str]]:
    grid: list[list[list[str]]] = [
        [[] for _ in range(table_data.num_cols)]
        for _ in range(table_data.num_rows)
    ]
    for cell in table_data.table_cells:
        text = " ".join(cell.text.split())
        row = cell.start_row_offset_idx
        column = cell.start_col_offset_idx
        if text and row < table_data.num_rows and column < table_data.num_cols:
            if text not in grid[row][column]:
                grid[row][column].append(text)

    rows = [[" ".join(values) for values in row] for row in grid]
    nonempty_columns = [
        column
        for column in range(table_data.num_cols)
        if any(row[column] for row in rows)
    ]

    kept_columns: list[int] = []
    for column in nonempty_columns:
        if kept_columns and all(
            row[column] == row[kept_columns[-1]] for row in rows
        ):
            continue
        kept_columns.append(column)

    compacted = [[row[column] for column in kept_columns] for row in rows]
    return [row for row in compacted if any(row)]


def drop_empty_columns(rows: list[list[str]]) -> list[list[str]]:
    if not rows:
        return []
    width = max(len(row) for row in rows)
    padded_rows = [row + [""] * (width - len(row)) for row in rows]
    columns = [
        column
        for column in range(width)
        if any(row[column] for row in padded_rows)
    ]
    return [[row[column] for column in columns] for row in padded_rows]


def markdown_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""

    width = max(len(row) for row in rows)
    padded_rows = [row + [""] * (width - len(row)) for row in rows]
    separator = "| " + " | ".join("---" for _ in range(width)) + " |"
    rendered_rows = [
        "| " + " | ".join(cell.replace("|", r"\|") for cell in row) + " |"
        for row in padded_rows
    ]
    return "\n".join((rendered_rows[0], separator, *rendered_rows[1:]))


def render_table(table_data: Any) -> str:
    if is_running_header(table_data):
        return ""

    groups = year_column_groups(table_data)
    if groups is None:
        groups = wide_header_column_groups(table_data)
    rows = (
        drop_empty_columns(rows_for_groups(table_data, groups))
        if groups is not None
        else sparse_table_rows(table_data)
    )
    contents = format_contents_table(rows)
    if contents is not None:
        return "\n".join(contents)
    return markdown_table(rows)


def replace_markdown_tables(markdown: str, tables: list[Any]) -> str:
    lines = markdown.splitlines()
    output: list[str] = []
    table_index = 0
    index = 0

    while index < len(lines):
        line = lines[index].strip()
        if line.startswith("|") and line.endswith("|"):
            while index < len(lines):
                line = lines[index].strip()
                if not line.startswith("|") or not line.endswith("|"):
                    break
                index += 1

            if table_index >= len(tables):
                raise ValueError("Docling Markdown contains an unmatched table")
            rendered = render_table(tables[table_index].data)
            if rendered:
                output.extend(rendered.splitlines())
            table_index += 1
            continue

        output.append(lines[index])
        index += 1

    if table_index != len(tables):
        raise ValueError(
            f"Docling exported {table_index} tables but contains {len(tables)} table items"
        )

    return re.sub(r"\n{3,}", "\n\n", "\n".join(output)).strip()


def make_markdown(document: Any, filing: dict[str, Any]) -> str:
    body = replace_markdown_tables(
        document.export_to_markdown(compact_tables=True),
        document.tables,
    )
    body = re.sub(
        r"\[([^\]]+)\]\(#i[0-9a-fA-F]+(?:_\d+)?\)",
        r"\1",
        body,
    ).strip()

    title = f"# {filing['ticker']} {filing['form']}"
    report_date = filing.get("report_date")
    if report_date:
        title += f" - Fiscal year ended {report_date}"
    return f"{title}\n\n{body}\n"


def convert_files(overwrite: bool) -> None:
    source_manifest, source_records = load_source_records()
    source_files = find_htm_files(SOURCE_DIR)
    if not source_files:
        raise FileNotFoundError(f"No .htm files found in {SOURCE_DIR}")

    output_records: list[dict[str, Any]] = []
    converted_count = 0
    skipped_count = 0

    for source_path in source_files:
        relative_source = source_path.relative_to(SOURCE_DIR)
        relative_markdown = relative_source.with_suffix(".md")
        markdown_path = OUTPUT_DIR / relative_markdown
        record = source_records.get(relative_source.as_posix())
        if record is None:
            raise ValueError(
                f"Source file is missing from {SOURCE_MANIFEST}: {relative_source}"
            )

        status = "converted"
        if markdown_path.exists() and not overwrite:
            status = "skipped_existing"
            skipped_count += 1
            print(f"Skipped existing: {relative_markdown}")
        else:
            source_url = record.get("source_url")
            if not isinstance(source_url, str):
                raise ValueError(
                    f"Source manifest entry is missing source_url: {relative_source}"
                )

            converter = DocumentConverter(
                allowed_formats=[InputFormat.XML_XBRL],
                format_options={
                    InputFormat.XML_XBRL: XBRLFormatOption(
                        backend_options=XBRLBackendOptions(
                            enable_remote_fetch=True,
                            source_uri=source_url,
                        )
                    )
                },
            )
            result = converter.convert(str(source_path))
            if result.status is not ConversionStatus.SUCCESS:
                raise ValueError(
                    f"Docling conversion failed for {relative_source}: {result.status}"
                )

            markdown = make_markdown(result.document, record)
            if not markdown.strip():
                raise ValueError(f"Docling produced empty Markdown: {relative_source}")
            markdown_path.parent.mkdir(parents=True, exist_ok=True)
            markdown_path.write_text(markdown, encoding="utf-8")
            converted_count += 1
            print(f"Converted: {relative_source} -> {relative_markdown}")

        output_records.append(
            {
                **record,
                "source_path": relative_source.as_posix(),
                "local_path": relative_markdown.as_posix(),
                "status": status,
            }
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_manifest = {
        "source": source_manifest.get("source"),
        "form": source_manifest.get("form"),
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "converter": "Docling XBRL",
        "source_manifest": "../downloads/manifest.json",
        "source_count": len(source_files),
        "converted_count": converted_count,
        "skipped_count": skipped_count,
        "failed_count": 0,
        "filings": output_records,
    }
    OUTPUT_MANIFEST.write_text(
        json.dumps(output_manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"Finished: {converted_count} converted, {skipped_count} skipped, "
        f"{OUTPUT_MANIFEST}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Convert downloaded .htm inline-XBRL filings to Markdown with Docling."
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Regenerate Markdown files that already exist.",
    )
    args = parser.parse_args()
    convert_files(overwrite=args.overwrite)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
