"""Compare the one-time SQLite migration backup with current PostgreSQL row counts."""

import argparse
import sqlite3
from pathlib import Path

import psycopg

from migrate_to_postgres import TABLES, pg_params
from postgres_database import settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sqlite_backup", type=Path)
    args = parser.parse_args()
    if not args.sqlite_backup.is_file():
        parser.error("SQLite backup does not exist")
    with sqlite3.connect(args.sqlite_backup) as old, psycopg.connect(**pg_params(settings()["PG_DB"])) as new:
        mismatches = []
        for table in TABLES:
            source = old.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            destination = new.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            if source != destination:
                mismatches.append((table, source, destination))
        foreign_keys = new.execute("""SELECT COUNT(*) FROM pg_constraint
            WHERE contype='f' AND connamespace='public'::regnamespace""").fetchone()[0]
        print(f"Checked {len(TABLES)} tables; PostgreSQL foreign keys: {foreign_keys}")
        if mismatches:
            for table, source, destination in mismatches:
                print(f"{table}: SQLite={source}, PostgreSQL={destination}")
            raise SystemExit(1)
        print("Every migrated table count matches the SQLite backup")


if __name__ == "__main__":
    main()
