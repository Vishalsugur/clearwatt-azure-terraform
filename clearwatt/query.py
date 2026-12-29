"""Run the SQL files in sql/ with DuckDB on a local copy of the data.

Views available in every query:
  prices   - clean price rows (clean/**/*.parquet)
  rejected - rows that failed quality checks (rejected/**/*.parquet)
  runs     - one row per pipeline run (runs/**/*.json)
"""

from __future__ import annotations

from pathlib import Path

import duckdb


def connect(data_dir: str | Path) -> duckdb.DuckDBPyConnection:
    root = Path(data_dir)
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    sources = {
        "prices": ("clean", "read_parquet('{glob}', union_by_name = true)", "*.parquet"),
        "rejected": ("rejected", "read_parquet('{glob}', union_by_name = true)", "*.parquet"),
        "runs": ("runs", "read_json_auto('{glob}', union_by_name = true)", "*.json"),
    }
    for view, (folder, reader, pattern) in sources.items():
        files = list((root / folder).rglob(pattern))
        if files:
            glob = (root / folder / "**" / pattern).as_posix()
            con.execute(f"CREATE VIEW {view} AS SELECT * FROM {reader.format(glob=glob)}")
    return con


def run_sql_file(data_dir: str | Path, sql_file: str | Path):
    con = connect(data_dir)
    return con.execute(Path(sql_file).read_text(encoding="utf-8")).df()
