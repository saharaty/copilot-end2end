from dataclasses import dataclass
from pathlib import Path

from convert_html_to_markdown import (
    find_htm_files,
    render_table,
)


@dataclass
class Cell:
    text: str
    start_row_offset_idx: int
    end_row_offset_idx: int
    start_col_offset_idx: int
    end_col_offset_idx: int
    row_span: int
    col_span: int


@dataclass
class TableData:
    num_rows: int
    num_cols: int
    table_cells: list[Cell]


def cell(row: int, start: int, end: int, text: str) -> Cell:
    return Cell(
        text=text,
        start_row_offset_idx=row,
        end_row_offset_idx=row + 1,
        start_col_offset_idx=start,
        end_col_offset_idx=end,
        row_span=1,
        col_span=end - start,
    )


def test_finds_htm_but_not_html_inputs(tmp_path: Path) -> None:
    (tmp_path / "2021").mkdir()
    (tmp_path / "2021" / "report.htm").touch()
    (tmp_path / "2021" / "upper.HTM").touch()
    (tmp_path / "2021" / "report.html").touch()

    assert [path.name for path in find_htm_files(tmp_path)] == [
        "report.htm",
        "upper.HTM",
    ]


def test_renders_spanned_year_columns_without_layout_duplicates() -> None:
    table = TableData(
        num_rows=3,
        num_cols=12,
        table_cells=[
            cell(0, 0, 3, ""),
            cell(0, 3, 12, "As of December 31,"),
            cell(1, 0, 3, ""),
            cell(1, 3, 6, "2020"),
            cell(1, 6, 9, ""),
            cell(1, 9, 12, "2021"),
            cell(2, 0, 3, "Cash and cash equivalents"),
            cell(2, 3, 4, "$"),
            cell(2, 4, 5, "26,465"),
            cell(2, 5, 6, ""),
            cell(2, 6, 9, ""),
            cell(2, 9, 10, "$"),
            cell(2, 10, 11, "20,945"),
            cell(2, 11, 12, ""),
        ],
    )

    assert render_table(table) == "\n".join(
        [
            "| --- | --- | --- |",
            "|  | As of December 31, |  |",
            "|  | 2020 | 2021 |",
            "| Cash and cash equivalents | $ 26,465 | $ 20,945 |",
        ]
    )


def test_keeps_columns_after_comparison_years() -> None:
    table = TableData(
        num_rows=2,
        num_cols=13,
        table_cells=[
            cell(0, 0, 2, ""),
            cell(0, 2, 4, "2022"),
            cell(0, 4, 6, ""),
            cell(0, 6, 8, "2021"),
            cell(0, 8, 10, ""),
            cell(0, 10, 13, "Percentage Change"),
            cell(1, 0, 2, "Revenue"),
            cell(1, 2, 4, "100"),
            cell(1, 4, 6, ""),
            cell(1, 6, 8, "90"),
            cell(1, 8, 10, ""),
            cell(1, 10, 13, "11%"),
        ],
    )

    assert render_table(table) == "\n".join(
        [
            "| --- | --- | --- | --- |",
            "|  | 2022 | 2021 | Percentage Change |",
            "| Revenue | 100 | 90 | 11% |",
        ]
    )


def test_groups_wide_tables_by_headers_and_joins_currency_cells() -> None:
    table = TableData(
        num_rows=2,
        num_cols=16,
        table_cells=[
            cell(0, 0, 1, "(In millions)"),
            cell(0, 3, 4, "June 30, 2020"),
            cell(0, 7, 8, "Acquisitions"),
            cell(0, 11, 12, "Other"),
            cell(0, 15, 16, "June 30, 2022"),
            cell(1, 0, 1, "Revenue"),
            cell(1, 2, 3, "$"),
            cell(1, 3, 4, "100"),
            cell(1, 6, 7, "$"),
            cell(1, 7, 8, "(5"),
            cell(1, 8, 9, ")"),
            cell(1, 10, 11, "$"),
            cell(1, 11, 12, "2"),
            cell(1, 14, 15, "$"),
            cell(1, 15, 16, "97"),
        ],
    )

    assert render_table(table) == "\n".join(
        [
            "| --- | --- | --- | --- | --- |",
            "| (In millions) | June 30, 2020 | Acquisitions | Other | June 30, 2022 |",
            "| Revenue | $ 100 | $ (5) | $ 2 | $ 97 |",
        ]
    )


def test_drops_repeated_table_of_contents_page_headers() -> None:
    table = TableData(
        num_rows=2,
        num_cols=6,
        table_cells=[
            cell(1, 0, 3, "Table of Contents"),
            cell(1, 3, 6, "Alphabet Inc."),
        ],
    )

    assert render_table(table) == ""
