"""Live PostgreSQL adapter smoke checks; writes roll back inside a savepoint."""

import unittest

from database import DEFAULT_DB, connect, use_postgres


@unittest.skipUnless(use_postgres(), "Local PostgreSQL is not configured")
class PostgresAdapterTests(unittest.TestCase):
    def test_positional_named_rows_and_transactional_insert(self):
        with connect(DEFAULT_DB) as db:
            row = db.execute("SELECT symbol FROM stock_master WHERE symbol=?", ("RELIANCE",)).fetchone()
            self.assertEqual(row[0], row["symbol"])
            db.raw.execute("SAVEPOINT adapter_check")
            try:
                result = db.execute("""INSERT INTO trade_history
                    (symbol,trade_type,entry_date,entry_price,quantity,status,created_at)
                    VALUES(?,?,?,?,?,?,?)""",
                    ("RELIANCE", "paper", "2026-11-24", 100, 1, "open", "2026-11-24"))
                self.assertIsNotNone(result.lastrowid)
                self.assertEqual(db.execute("SELECT status FROM trade_history WHERE id=?",
                                            (result.lastrowid,)).fetchone()[0], "open")
                db.execute("INSERT INTO stock_master(symbol,last_updated) VALUES(?,?)",
                           ("__PG_ADAPTER_TEST__", "2026-11-24"))
                first = db.execute("INSERT OR IGNORE INTO watchlist(symbol,added_at) VALUES(?,?)",
                                   ("__PG_ADAPTER_TEST__", "2026-11-24"))
                second = db.execute("INSERT OR IGNORE INTO watchlist(symbol,added_at) VALUES(?,?)",
                                    ("__PG_ADAPTER_TEST__", "2026-11-24"))
                self.assertEqual(first.rowcount, 1)
                self.assertEqual(second.rowcount, 0)
                backtest = db.execute("""INSERT INTO backtest_runs
                    (run_timestamp,strategy_version,mode,configuration_json,metrics_json,summary_json)
                    VALUES(?,?,?,?,?,?)""",
                    ("2026-11-24", 7, "adapter_check", "{}", "{}", "{}"))
                self.assertIsNotNone(backtest.lastrowid)
            finally:
                db.raw.execute("ROLLBACK TO SAVEPOINT adapter_check")
