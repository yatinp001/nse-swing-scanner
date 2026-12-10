# Local PostgreSQL database

The FastAPI app and scheduled scanner use the existing project with PostgreSQL as the active research database. Connection values are read from `.env.local` (ignored by Git) or `PG_*` environment variables. Do not commit `.env.local` or expose the database port outside localhost. SQLite is retained as a migration backup and for isolated tests; routine app writes go to PostgreSQL.

## Logical structure

| Area | Tables | Key relationships and constraints |
|---|---|---|
| Instruments and prices | `stock_master`, `historical_ohlcv` | `stock_master.symbol` primary key; OHLCV `(symbol, trading_date)` primary key, FK to stock, date index. Source, quality and source timestamp are kept with each candle. |
| Daily research | `scan_runs`, `daily_scan_results`, `market_snapshots`, `market_snapshot_versions`, `data_quality_logs` | A scan is unique by `(trading_date, source, strategy_version)`; a stock appears once per scan. Market version is linked to scan ID; the original daily result payload is retained. |
| Strategy and portfolio | `strategy_versions`, `weekly_portfolios`, `portfolio_positions`, `portfolio_outcomes`, `app_settings` | Weekly selection is unique by `(week_start, strategy_version)`. Positions are unique by `(portfolio_id, symbol)` and rank. Outcomes are separate from immutable selections. |
| Signals and trades | `signal_history`, `signal_outcomes`, `trade_history`, `trade_exit_reviews`, `watchlist` | A signal is unique by `(symbol, trading_date, strategy_version)`; later outcomes are separate. Paper/manual trades are distinct from backtest trades. `trade_history` stores the user's planned stop and target; one daily exit review is keyed by `(trade_id, trading_date)`. |
| Historical testing | `backtest_runs`, `backtest_trades` | Every simulated trade links to its run, with `(run_id, symbol, signal_date)` unique. Configuration, metrics and full summary are retained per run. |
| Schema control | `schema_migrations` | Versioned DDL, applied transactionally. |

All tables preserve the existing schema and indexes from `database.py`. Schema version 4 adds planned stop/target and daily exit reviews without changing prior trades. IDs for scan, portfolio, signal, trade, backtest and quality records are PostgreSQL identity columns. Foreign keys and uniqueness constraints are enforced by PostgreSQL. Legacy JSON payload columns remain text for compatibility with the existing code; typed searchable fields are kept in separate columns.

## Setup and migration

1. Install PostgreSQL locally and keep its service running.
2. Copy `.env.example` to `.env.local` and set local connection values.
3. Install Python requirements: `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`.
4. With the existing SQLite database still present, run `.\.venv\Scripts\python.exe migrate_to_postgres.py` **once**. The script creates `NSE_SCANNER`, takes a consistent SQLite backup under `output/backups`, creates all PostgreSQL tables and copies history inside one PostgreSQL transaction. It refuses to overwrite an already populated PostgreSQL OHLCV table.
5. Start the existing FastAPI and React apps normally. `GET /api/database/status` shows the active engine, database, schema version and record counts.

For a fresh installation with no SQLite history, run `migrate_to_postgres.py --create-only` instead of the one-time copy command.

The 24 November 2026 migration copied 499 instruments, 121,437 candles, four scan runs, four weekly portfolio snapshots, nine signals and 11 backtest runs. It did not generate new market observations.

## Backup and recovery

Use `pg_dump -Fc -f <backup-file> -h localhost -p 5432 -U postgres NSE_SCANNER` for a consistent PostgreSQL backup. Supply the password through the local PostgreSQL password prompt or secure environment, never in a shared command or repository file. A first PostgreSQL dump was created at `output/backups/nse-scanner-20261124.dump`. Test restore to a **separate** database with `createdb` and `pg_restore` before relying on a backup. The original SQLite copy is at `output/backups/scanner-20261124-002242-548053.sqlite3` and can be inspected read-only. Stop the API and scheduled scan before restoring the active database.

## Current boundaries

Market CSV/JSON output remains for exports and compatibility; PostgreSQL stores historical research records. The free data provider does not supply a point-in-time historical NSE constituent archive or a corporate-event calendar. Those fields cannot be fabricated from the database migration.
