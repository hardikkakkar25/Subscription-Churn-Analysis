"""
Build the SQLite database for the project from scratch:

  1. Load data/raw/*.csv into raw_* tables (unvalidated, as the "source system"
     produced them).
  2. Run sql/01_schema.sql to create the clean table structures.
  3. Run sql/02_data_cleaning.sql to populate the clean tables from raw_*,
     fixing duplicates and overlapping subscription periods.

Run this after scripts/generate_data.py. The whole pipeline is deterministic
(fixed random seed), so re-running it end-to-end always reproduces the same
database -- a basic but important property for any real analytics pipeline.
"""

import sqlite3
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = ROOT / "data" / "raw"
DB_PATH = ROOT / "data" / "subscription_churn.db"
SQL_DIR = ROOT / "sql"


def load_raw_tables(conn):
    for name in ["users", "subscriptions", "events"]:
        df = pd.read_csv(DATA_RAW / f"{name}.csv")
        df.to_sql(f"raw_{name}", conn, if_exists="replace", index=False)
        print(f"  loaded raw_{name}: {len(df):,} rows")


def run_sql_file(conn, path):
    sql = path.read_text()
    conn.executescript(sql)
    print(f"  ran {path.name}")


def main():
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    try:
        print("Loading raw CSVs into SQLite...")
        load_raw_tables(conn)

        print("\nBuilding clean schema...")
        run_sql_file(conn, SQL_DIR / "01_schema.sql")

        print("\nCleaning data (dedup events, fix overlapping subscriptions)...")
        run_sql_file(conn, SQL_DIR / "02_data_cleaning.sql")

        conn.commit()

        # Quick before/after sanity check
        raw_events = conn.execute("SELECT COUNT(*) FROM raw_events").fetchone()[0]
        clean_events = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        raw_subs = conn.execute("SELECT COUNT(*) FROM raw_subscriptions").fetchone()[0]
        clean_subs = conn.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0]
        missing_engagement = conn.execute(
            "SELECT COUNT(*) FROM qa_missing_engagement_data"
        ).fetchone()[0]

        print(f"\nevents:        raw {raw_events:,} -> clean {clean_events:,} "
              f"({raw_events - clean_events} duplicates removed)")
        print(f"subscriptions: raw {raw_subs:,} -> clean {clean_subs:,} (row count unchanged; "
              f"overlapping end_dates were clamped, not dropped)")
        print(f"QA flag: {missing_engagement} active users have no login events on record")
        print(f"\nDatabase ready at {DB_PATH}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
