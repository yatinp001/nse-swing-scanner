"""Create local PostgreSQL database and copy the existing SQLite research history once.

The source is backed up before reading. The copy is one PostgreSQL transaction;
existing destination records are never deleted by a rerun.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import psycopg
from psycopg import sql

from database import DEFAULT_DB, MIGRATIONS, backup_database, timestamp
from postgres_database import migrate, settings


TABLES = (
    "stock_master", "historical_ohlcv", "scan_runs", "market_snapshots", "strategy_versions",
    "daily_scan_results", "weekly_portfolios", "portfolio_positions", "portfolio_outcomes",
    "signal_history", "signal_outcomes", "trade_history", "backtest_runs", "backtest_trades",
    "data_quality_logs", "watchlist", "app_settings", "market_snapshot_versions",
)
IDENTITIES = ("scan_runs", "weekly_portfolios", "signal_history", "trade_history", "backtest_runs", "data_quality_logs")


def pg_params(database: str) -> dict:
    config = settings()
    return dict(host=config.get("PG_HOST", "localhost"), port=config.get("PG_PORT", "5432"),
                dbname=database, user=config.get("PG_USER", "postgres"),
                password=config.get("PG_PASSWORD", ""), connect_timeout=5)


def create_database() -> None:
    name = settings()["PG_DB"]
    with psycopg.connect(**pg_params("postgres"), autocommit=True) as db:
        if not db.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
            db.execute(sql.SQL("CREATE DATABASE {} ENCODING 'UTF8'").format(sql.Identifier(name)))
            print(f"Created database {name}")


def copy_history(source: Path = DEFAULT_DB) -> dict[str, int]:
    if not source.is_file():
        raise FileNotFoundError(source)
    backup = backup_database(source)
    print(f"SQLite backup: {backup}")
    migrate(MIGRATIONS, timestamp())
    counts = {}
    with sqlite3.connect(backup) as old, psycopg.connect(**pg_params(settings()["PG_DB"])) as new:
        old.row_factory = sqlite3.Row
        existing = new.execute("SELECT COUNT(*) FROM historical_ohlcv").fetchone()[0]
        if existing:
            raise RuntimeError("PostgreSQL already has OHLCV records; refusing to overwrite them")
        new.execute("DELETE FROM strategy_versions WHERE id IN (1,4)")
        for table in TABLES:
            columns = [row[1] for row in old.execute(f'PRAGMA table_info("{table}")')]
            if not columns:
                continue
            query = sql.SQL("COPY {} ({}) FROM STDIN").format(
                sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, columns)))
            count = 0
            with new.cursor().copy(query) as writer:
                for row in old.execute(f'SELECT * FROM "{table}"'):
                    writer.write_row(tuple(row))
                    count += 1
            counts[table] = count
            print(f"{table}: {count}")
        for table in IDENTITIES:
            new.execute("SELECT setval(pg_get_serial_sequence(%s,'id'), COALESCE(MAX(id),1), MAX(id) IS NOT NULL) FROM "
                        + table, (table,))
    return counts


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create-only", action="store_true", help="Create empty PostgreSQL schema without importing SQLite")
    args = parser.parse_args()
    create_database()
    if args.create_only:
        migrate(MIGRATIONS, timestamp())
        print("PostgreSQL schema ready")
    else:
        copy_history()
