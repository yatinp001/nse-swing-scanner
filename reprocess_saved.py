"""Rebuild a new strategy-version portfolio from the last verified saved scan."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from database import DEFAULT_DB, backup_database, connect, rows, use_postgres
from repository import STRATEGY_VERSION, get_settings, persist_scan, week_start
from screener import scan_file_lock


def rebuild(output: Path = Path("output"), db_path: Path = DEFAULT_DB) -> dict:
    quality = json.loads((output / "scan_status.json").read_text(encoding="utf-8"))
    market = json.loads((output / "market_analysis.json").read_text(encoding="utf-8"))
    ranked = pd.read_csv(output / "all_scores.csv")
    if not quality.get("sufficient") or quality.get("status") != "complete" or ranked.empty:
        raise ValueError("A quality-approved saved scan is required")
    if str(ranked.iloc[0]["date"]) != quality["data_date"] or market["date"] != quality["data_date"]:
        raise ValueError("Score, quality and market dates do not match")
    settings = get_settings(db_path)
    version = settings["strategy_version"]
    if version != STRATEGY_VERSION:
        raise ValueError("Active user settings differ from this code version; use a fresh scan")
    with scan_file_lock(output):
        with connect(db_path) as db:
            if db.execute("SELECT 1 FROM weekly_portfolios WHERE week_start=? AND strategy_version=?",
                          (week_start(quality["data_date"]), version)).fetchone():
                raise ValueError("This strategy-version weekly snapshot already exists")
            symbols = ranked.loc[(ranked["eligible"] == True) &
                                 (ranked["score"] >= settings["config"]["minimum_score"]), "symbol"].tolist()
            histories = {}
            for symbol in symbols:
                observations = rows(db, """SELECT trading_date,open,high,low,close,volume
                  FROM historical_ohlcv WHERE symbol=? AND trading_date<=? ORDER BY trading_date""",
                  (symbol, quality["data_date"]))
                if observations:
                    frame = pd.DataFrame(observations).set_index("trading_date")
                    frame.index = pd.to_datetime(frame.index)
                    frame.columns = [column.capitalize() for column in frame.columns]
                    histories[symbol] = frame
        if db_path.exists():
            if use_postgres(db_path):
                from postgres_database import backup as backup_postgres
                backup_postgres()
            else:
                backup_database(db_path)
        ranked.attrs["scan_quality"] = quality
        ranked.attrs["market_analysis"] = market
        ranked.attrs["histories"] = histories
        return persist_scan(ranked, output, db_path=db_path)


if __name__ == "__main__":
    result = rebuild()
    print(json.dumps({"classification": result["classification"],
                      "market_regime": result["market_regime"]["name"],
                      "selected_count": len(result["positions"]),
                      "reason": result.get("reason"), "rejections": result["rejections"]}, indent=2))
