"""
Export the dbt mart tables from DuckDB to small CSV files the dashboard reads.

Why a separate export step? The DuckDB database (dbt/credit.duckdb) is a local,
git-ignored build artifact. Exporting the marts to dashboard/data/ gives the
dashboard a small, versionable "serving layer" that also works when the app is
hosted online, where the database doesn't exist.

Run after `dbt build`:
    python dashboard/export_marts.py
"""

from __future__ import annotations

import logging
from pathlib import Path

import duckdb

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "dbt" / "credit.duckdb"
OUT_DIR = Path(__file__).resolve().parent / "data"

TABLES = [
    "mart_delinquency_rates",
    "mart_vintage_performance",
    "dim_borrower_risk",
    "fct_loan_performance",
]


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit(f"{DB_PATH} not found - run `dbt build` in the dbt folder first")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        for table in TABLES:
            df = con.execute(f"select * from main.{table}").df()
            path = OUT_DIR / f"{table}.csv"
            df.to_csv(path, index=False)
            log.info("exported %s rows -> %s", f"{len(df):,}", path.relative_to(ROOT))
    finally:
        con.close()


if __name__ == "__main__":
    main()
