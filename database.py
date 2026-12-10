"""Versioned persistence for scans, market history, portfolios and research records."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager, closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd


IST = ZoneInfo("Asia/Kolkata")
DEFAULT_DB = Path(__file__).resolve().parent / "output" / "scanner.sqlite3"


def use_postgres(path: Path = DEFAULT_DB) -> bool:
    from postgres_database import enabled
    return Path(path).resolve() == DEFAULT_DB.resolve() and enabled()


def timestamp() -> str:
    return datetime.now(IST).isoformat()


@contextmanager
def connect(path: Path = DEFAULT_DB):
    if use_postgres(path):
        from postgres_database import connect as postgres_connect
        with postgres_connect() as db:
            yield db
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA journal_mode=WAL")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def backup_database(path: Path = DEFAULT_DB) -> Path | None:
    if not path.exists():
        return None
    backup = path.parent / "backups" / f"scanner-{datetime.now(IST):%Y%m%d-%H%M%S-%f}.sqlite3"
    backup.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(backup)) as target:
        source.backup(target)
    return backup


def restore_database(backup: Path, target: Path = DEFAULT_DB) -> Path | None:
    """Restore a verified SQLite backup; caller must first stop API and scanner processes."""
    backup, target = Path(backup).resolve(), Path(target).resolve()
    if backup == target or not backup.is_file():
        raise ValueError("Select an existing backup different from the target database")
    with closing(sqlite3.connect(f"file:{backup.as_posix()}?mode=ro", uri=True)) as source:
        if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Backup failed SQLite integrity check")
        previous = backup_database(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(target)) as destination:
            source.backup(destination)
    return previous


MIGRATIONS = {
    1: """
    CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS stock_master(
      symbol TEXT PRIMARY KEY, company_name TEXT, exchange TEXT NOT NULL DEFAULT 'NSE',
      sector TEXT, industry TEXT, listing_status TEXT NOT NULL DEFAULT 'unknown',
      instrument_type TEXT NOT NULL DEFAULT 'EQUITY', last_updated TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS historical_ohlcv(
      symbol TEXT NOT NULL REFERENCES stock_master(symbol), trading_date TEXT NOT NULL,
      open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL,
      adjusted_close REAL, volume INTEGER NOT NULL, source TEXT NOT NULL,
      quality_status TEXT NOT NULL, source_timestamp TEXT, PRIMARY KEY(symbol,trading_date));
    CREATE INDEX IF NOT EXISTS idx_ohlcv_date ON historical_ohlcv(trading_date);
    CREATE TABLE IF NOT EXISTS scan_runs(
      id INTEGER PRIMARY KEY AUTOINCREMENT, scan_timestamp TEXT NOT NULL, trading_date TEXT NOT NULL,
      source TEXT NOT NULL, strategy_version INTEGER NOT NULL, status TEXT NOT NULL,
      attempted INTEGER, successful INTEGER, coverage_pct REAL,
      UNIQUE(trading_date,source,strategy_version));
    CREATE TABLE IF NOT EXISTS market_snapshots(
      trading_date TEXT PRIMARY KEY, scan_id INTEGER REFERENCES scan_runs(id),
      nifty50_json TEXT, bank_nifty_json TEXT, midcap_json TEXT,
      advances INTEGER, declines INTEGER, unchanged INTEGER, breadth_pct REAL,
      sectors_json TEXT, regime TEXT, coverage_pct REAL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS daily_scan_results(
      scan_id INTEGER NOT NULL REFERENCES scan_runs(id), symbol TEXT NOT NULL REFERENCES stock_master(symbol),
      trading_date TEXT NOT NULL, score REAL, trend_score REAL, rsi_score REAL,
      volume_score REAL, breakout_score REAL, relative_score REAL, macd_score REAL,
      entry_low REAL, entry_high REAL, stop REAL, target1 REAL, target2 REAL,
      risk_reward REAL, eligible INTEGER NOT NULL, rejection_reason TEXT,
      quality_status TEXT NOT NULL, payload_json TEXT NOT NULL,
      PRIMARY KEY(scan_id,symbol));
    CREATE INDEX IF NOT EXISTS idx_scan_score ON daily_scan_results(scan_id,eligible,score DESC);
    CREATE TABLE IF NOT EXISTS strategy_versions(
      id INTEGER PRIMARY KEY, name TEXT NOT NULL, config_json TEXT NOT NULL,
      effective_at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 0, parent_version INTEGER);
    CREATE TABLE IF NOT EXISTS weekly_portfolios(
      id INTEGER PRIMARY KEY AUTOINCREMENT, week_start TEXT NOT NULL, week_end TEXT NOT NULL,
      created_at TEXT NOT NULL, strategy_version INTEGER NOT NULL REFERENCES strategy_versions(id),
      scan_id INTEGER REFERENCES scan_runs(id), capital REAL NOT NULL, allocated_capital REAL NOT NULL,
      planned_risk REAL NOT NULL, market_regime TEXT, selected_count INTEGER NOT NULL,
      classification TEXT NOT NULL, expected_return_pct REAL, expected_downside_pct REAL,
      status TEXT NOT NULL, diagnostics_json TEXT NOT NULL,
      UNIQUE(week_start,strategy_version));
    CREATE TABLE IF NOT EXISTS portfolio_positions(
      portfolio_id INTEGER NOT NULL REFERENCES weekly_portfolios(id),
      symbol TEXT NOT NULL REFERENCES stock_master(symbol), rank INTEGER NOT NULL,
      score REAL NOT NULL, entry_reference REAL NOT NULL, stop REAL NOT NULL,
      target1 REAL, target2 REAL, quantity INTEGER NOT NULL,
      investment REAL NOT NULL, weight_pct REAL NOT NULL, planned_risk REAL NOT NULL,
      sector TEXT, expected_return_pct REAL, expected_downside_pct REAL,
      status TEXT NOT NULL, diagnostics_json TEXT NOT NULL,
      PRIMARY KEY(portfolio_id,symbol), UNIQUE(portfolio_id,rank));
    CREATE TABLE IF NOT EXISTS portfolio_outcomes(
      portfolio_id INTEGER NOT NULL REFERENCES weekly_portfolios(id), symbol TEXT NOT NULL,
      actual_entry REAL, actual_exit REAL, exit_date TEXT, realized_net_pnl REAL,
      outcome TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(portfolio_id,symbol));
    CREATE TABLE IF NOT EXISTS signal_history(
      id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL REFERENCES stock_master(symbol),
      signal_timestamp TEXT NOT NULL, trading_date TEXT NOT NULL, strategy_version INTEGER NOT NULL,
      original_score REAL NOT NULL, original_indicators_json TEXT NOT NULL,
      original_entry REAL NOT NULL, original_stop REAL NOT NULL,
      original_target1 REAL, original_target2 REAL,
      source TEXT NOT NULL, original_json TEXT NOT NULL,
      UNIQUE(symbol,trading_date,strategy_version));
    CREATE TABLE IF NOT EXISTS signal_outcomes(
      signal_id INTEGER PRIMARY KEY REFERENCES signal_history(id),
      outcome TEXT NOT NULL, exit_date TEXT, exit_price REAL, mfe_pct REAL, mae_pct REAL,
      updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS trade_history(
      id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL REFERENCES stock_master(symbol),
      trade_type TEXT NOT NULL CHECK(trade_type IN ('paper','manual')),
      entry_date TEXT NOT NULL, exit_date TEXT, entry_price REAL NOT NULL,
      exit_price REAL, quantity INTEGER NOT NULL, charges REAL NOT NULL DEFAULT 0,
      slippage REAL NOT NULL DEFAULT 0, gross_pnl REAL, net_pnl REAL,
      status TEXT NOT NULL, notes TEXT, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS backtest_runs(
      id INTEGER PRIMARY KEY AUTOINCREMENT, run_timestamp TEXT NOT NULL,
      strategy_version INTEGER NOT NULL, mode TEXT NOT NULL, start_date TEXT,
      end_date TEXT, initial_capital REAL, configuration_json TEXT NOT NULL,
      metrics_json TEXT NOT NULL, benchmark_return_pct REAL, summary_json TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS idx_backtest_mode_time ON backtest_runs(mode,run_timestamp DESC);
    CREATE TABLE IF NOT EXISTS data_quality_logs(
      id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, source TEXT NOT NULL,
      fetch_timestamp TEXT NOT NULL, trading_date TEXT, error_type TEXT,
      missing_records INTEGER, stale_status TEXT, retry_status TEXT,
      details_json TEXT);
    CREATE TABLE IF NOT EXISTS watchlist(symbol TEXT PRIMARY KEY REFERENCES stock_master(symbol), added_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS app_settings(key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at TEXT NOT NULL);
    """,
    2: """
    CREATE TABLE IF NOT EXISTS backtest_trades(
      run_id INTEGER NOT NULL REFERENCES backtest_runs(id), symbol TEXT NOT NULL,
      signal_date TEXT NOT NULL, signal_score REAL, entry_date TEXT,
      exit_date TEXT, entry REAL, exit REAL, quantity INTEGER,
      net_pnl REAL, gross_pnl REAL, charges REAL, net_return_pct REAL,
      exit_reason TEXT, payload_json TEXT NOT NULL,
      PRIMARY KEY(run_id,symbol,signal_date));
    CREATE INDEX IF NOT EXISTS idx_backtest_trade_signal ON backtest_trades(signal_date,symbol);
    """,
    3: """
    CREATE TABLE IF NOT EXISTS market_snapshot_versions(
      scan_id INTEGER PRIMARY KEY REFERENCES scan_runs(id), trading_date TEXT NOT NULL,
      snapshot_json TEXT NOT NULL, regime TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS idx_market_snapshot_version_date ON market_snapshot_versions(trading_date);
    """,
    4: """
    ALTER TABLE trade_history ADD COLUMN stop_price REAL;
    ALTER TABLE trade_history ADD COLUMN target_price REAL;
    ALTER TABLE trade_history ADD COLUMN signal_week TEXT;
    CREATE INDEX IF NOT EXISTS idx_trade_status_symbol ON trade_history(status,symbol);
    CREATE TABLE IF NOT EXISTS trade_exit_reviews(
      trade_id INTEGER NOT NULL REFERENCES trade_history(id),
      trading_date TEXT NOT NULL, scan_id INTEGER REFERENCES scan_runs(id),
      action TEXT NOT NULL CHECK(action IN ('EXIT_ALERT','HOLD','CHECK_EXECUTION','DATA_PENDING','PLAN_MISSING')),
      reason TEXT NOT NULL, reference_close REAL, score REAL,
      source_timestamp TEXT NOT NULL, created_at TEXT NOT NULL,
      PRIMARY KEY(trade_id,trading_date));
    CREATE INDEX IF NOT EXISTS idx_exit_reviews_action_date ON trade_exit_reviews(action,trading_date);
    """,
}


def migrate(path: Path = DEFAULT_DB) -> None:
    if use_postgres(path):
        from postgres_database import migrate as postgres_migrate
        postgres_migrate(MIGRATIONS, timestamp())
        return
    with connect(path) as db:
        current = db.execute("PRAGMA user_version").fetchone()[0]
        existing_tables = db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()[0]
    if current < max(MIGRATIONS) and existing_tables:
        backup_database(path)
    for version, ddl in MIGRATIONS.items():
        if version <= current:
            continue
        with connect(path) as db:
            db.executescript(ddl)
            db.execute("INSERT INTO schema_migrations(version,applied_at) VALUES(?,?)", (version, timestamp()))
            db.execute(f"PRAGMA user_version={version}")
    with connect(path) as db:
        db.execute("INSERT OR IGNORE INTO strategy_versions(id,name,config_json,effective_at,active) VALUES(?,?,?,?,1)",
                   (1, "Legacy top-one technical", json.dumps({"weights": [20,15,20,20,15,10]}), timestamp()))
        db.execute("INSERT OR IGNORE INTO strategy_versions(id,name,config_json,effective_at,active,parent_version) VALUES(?,?,?,?,0,1)",
                   (4, "95+ basket research", json.dumps({"weights": [20,15,20,20,15,10],
                       "max_positions": 5, "max_portfolio_risk_pct": 1,
                       "max_sector_pct": 40, "max_correlation": .8}), timestamp()))


def upsert_stock(db: sqlite3.Connection, symbol: str, company: str | None = None,
                 industry: str | None = None, sector: str | None = None) -> None:
    db.execute("""INSERT INTO stock_master(symbol,company_name,industry,sector,last_updated)
      VALUES(?,?,?,?,?) ON CONFLICT(symbol) DO UPDATE SET
      company_name=COALESCE(excluded.company_name,stock_master.company_name),
      industry=COALESCE(excluded.industry,stock_master.industry),
      sector=COALESCE(excluded.sector,stock_master.sector),last_updated=excluded.last_updated""",
      (symbol, company, industry, sector, timestamp()))


def store_ohlcv(db: sqlite3.Connection, histories: dict[str, pd.DataFrame], source: str = "Yahoo Finance") -> int:
    from postgres_database import Connection as PostgresConnection
    insert_sql = """INSERT INTO historical_ohlcv(symbol,trading_date,open,high,low,close,
              adjusted_close,volume,source,quality_status,source_timestamp) VALUES(?,?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(symbol,trading_date) DO NOTHING"""
    postgres = isinstance(db, PostgresConnection)
    batch = []
    count = 0
    for symbol, frame in histories.items():
        upsert_stock(db, symbol)
        for date, row in frame.iterrows():
            values = (symbol, str(pd.Timestamp(date).date()), float(row["Open"]), float(row["High"]),
                      float(row["Low"]), float(row["Close"]), float(row["Close"]), int(row["Volume"]),
                      source, "adjusted_ohlcv", timestamp())
            if postgres:
                batch.append(values)
                if len(batch) >= 1000:
                    db.raw.cursor().executemany(insert_sql.replace("?", "%s"), batch)
                    batch.clear()
            else:
                db.execute(insert_sql, values)
            count += 1
    if batch:
        db.raw.cursor().executemany(insert_sql.replace("?", "%s"), batch)
    return count


def rows(db: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in db.execute(sql, params).fetchall()]
