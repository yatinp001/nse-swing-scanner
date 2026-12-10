# Existing NSE scanner: audit and implementation record

Update (24 November 2026): The SQLite structure described in this initial audit was subsequently migrated to local PostgreSQL `NSE_SCANNER`. See `DATABASE.md` and `IMPLEMENTATION_REPORT.md` for the current architecture and verification.

Audited on 23 November 2026 against the existing FastAPI, React/Vite, CSV/JSON/JSONL, PowerShell task and saved research outputs. The original application was preserved. Before the audit, the saved daily scorecard had only **2 of 500** symbols and was unverified. A later full scan stored **499 of 501** symbols (99.6%) for the completed 20 November session. On 23 November this remains a historical reference while the Nifty index's newer candle is incomplete.

| Area | Before work | Finding and action |
|---|---|---|
| 100-point technical scoring | Working | Weights 20/15/20/20/15/10 sum to 100; indicator and eligibility tests pass. Kept intact. |
| Weekly top 10 ranking | Working | Score, relative strength and volume tie breaks; Friday lock and no forced pick. Kept intact. |
| Market-data fetch/quality | Partially working | Free Yahoo adjusted daily bars and 90% coverage gate exist. Missing symbols and data delay remain provider limitations. |
| Market analysis | Partially working | Three indexes, breadth and industry proxies exist; unavailable indexes or low coverage now prevent portfolio regime claims. |
| Trade calculator | Working as an illustrative planner | Reference entry is last close, stop is signal day's low, target is gross 2R. Net 2R can be below 2 after costs. New portfolio sizing uses a total risk budget. |
| Individual backtest | Working as research | Chronological close-to-next-open and conservative same-bar exits; current-constituent survivorship bias and flat cost estimate remain. |
| Score-only basket backtest | Partially working | It previously used 1% risk **per trade**. Added configurable total portfolio risk for fair new runs. Previous negative outputs were retained. |
| CSV exports | Working | Score, shortlist and trade CSVs exist. Added optimized-trade export. |
| Historical database | Missing | Added versioned SQLite migrations, indexes, uniqueness, backups, legacy import and separate outcomes/trades. |
| Portfolio optimization | Missing | Added historical sample gate, expected net/downside objective, liquidity, ATR, correlation, industry concentration, cash and total risk constraints. |
| Weekly comparison | Missing | Added immutable week snapshots, stock changes, score deltas and maturity-gated simulated outcomes. |
| Historical probability analytics | Missing | Added validation-half score-band net win rate with Wilson interval only for sample ≥30. Other small samples show insufficient data. |
| Paper/manual trade record | Missing | Added separate database records and entry/exit UI; no broker execution. |
| Versioned settings | Missing | Added next-scan configuration versions; scoring weights remain fixed. |
| Scheduled scanning | Partially working | Weekday 17:00 India-time PowerShell task registration script exists; task registration and provider freshness must be verified on the local machine. |
| React dashboard | Working, incomplete for portfolio use | Preserved design and existing panels, added portfolio, comparison, analytics, trade history and settings. |

## Data migration and preservation

`database.py` creates schema versions 1–3. An existing SQLite schema is backed up before migration. Legacy CSV/JSON/JSONL records are imported with an explicit unverified status. No original weekly portfolio row or signal is overwritten by a new scan; a scan/date/version uniqueness constraint prevents duplicates. The database backup made before further verification is `output/backups/scanner-20261123-160544-283578.sqlite3`. Later versioned snapshots preserve the original regime-unavailable record and the corrected neutral-market record.

## Historical evidence and open limitations

The older score-only 52-week basket run at ₹30,000 with 20% per-stock cash cap and 1% **per-trade** risk lost 15.26% net across 73 trades; 23 were net winners. It is archived. The new **risk-matched** score-only basket, with 1% **total-portfolio** risk, lost 2.96% net across 53 trades (15 winners) and 29 active weeks; its validation half lost 1.32%. The constrained version-7 52-week run produced zero trades: 43 weeks had 95+ candidates, 25 had no individually viable stock, 6 lacked a positive risk-adjusted trailing portfolio objective and 12 failed regime/data protection. Zero trades provide no return or win-rate estimate. The equal-period baseline's loss does not prove that the zero-trade filter will be profitable in the future.

The historical universe is today's Nifty 500 membership, so survivorship bias remains. Yahoo adjusted OHLCV lacks reliable point-in-time constituents, complete delisting histories, event calendars and exact broker fees. NSE Industry is used as a sector proxy. Flat charges/slippage are estimates; STT, GST, exchange fees, stamp duty and DP charge are not separately modeled. Daily bars cannot determine intraday order sequence; when both stop and target touch, the stop wins. Do not label the strategy low risk or profitable from these results.
