# NSE weekly bullish stock scanner

This project scores the Nifty 500 each day and displays **up to 10** highest-scoring eligible stocks per selection week. The UI is **React (JavaScript + Vite)**, the API is **FastAPI**, and the active historical database is local **PostgreSQL**. The dashboard has ten focused pages reached from the sidebar or mobile page selector. It is a screening tool, not a prediction or an order system.

Database setup, table design, one-time SQLite migration and backup instructions are in [DATABASE.md](../DATABASE.md). The existing SQLite file remains a backed-up migration source; the application now reads and writes PostgreSQL when `.env.local` is configured.

The newer **weekly portfolio builder** is a separate constrained research layer. Its defaults are ₹30,000 capital, at most five positions, at most 20% cash per stock, at most 40% per NSE Industry proxy, pairwise absolute return correlation ≤0.80, and **1% total planned portfolio stop risk**. A 95/100 technical score is not a 95% win probability. The older trade calculator and score-only basket remain visible for comparison; their historical reports used different per-trade sizing assumptions where noted.

Configuration: cash/equity delivery, intended holding period **3–5 trading days**, weekday scanning after the market close, top **10** eligible candidates, minimum **80/100**, maximum **1% of cash capital** planned risk per trade, and a **2R** indicative target. A daily scan does not require a daily trade. Broker APIs are intentionally left for a later phase after the strategy has satisfactory measured results.

## Setup and run (PowerShell)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env.local)) { Copy-Item .env.example .env.local }
# Edit .env.local with your local PostgreSQL connection values.
.\.venv\Scripts\python.exe migrate_to_postgres.py # Run once if migrating an existing SQLite database
.\.venv\Scripts\python.exe screener.py
cd frontend
npm install
npm run build
cd ..
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser. FastAPI serves the compiled React frontend from `frontend/dist`. The page shows the weekly Top 10, a full indicator and score breakdown for each stock, a trade calculator, market analysis, historical performance, and a searchable full scorecard. **Run fresh scan** downloads and recalculates the data. The scheduled scan continues to run the CLI directly; the UI reads the same CSV output.

For React development, keep FastAPI running on port 8000 and run `npm run dev` from `frontend` in another terminal. Vite serves the UI on port 5173 and proxies `/api` to FastAPI. Run `npm run build` again before using the FastAPI-served UI after frontend edits.

For a small test: `.\.venv\Scripts\python.exe screener.py --symbols RELIANCE TCS INFY`.
Use `--output-dir output/quick_scan` for a limited test; a partial universe cannot pass the production 90% coverage gate.
For a cash position plan, add `--capital 100000` (replace with your actual available capital). Quantity is capped by both 1% planned risk and cash available; no leverage or order placement is used.

Output files:

- `output/all_scores.csv`: every stock that had enough usable data, with component points, status, and risk levels.
- `output/weekly_top10.csv`: up to 10 selected stocks, or an empty file if none qualifies. Friday's completed candle selects for the following week; the shortlist stays fixed through that week. Daily scans still refresh the full scorecard. The `selection_week` column names that week's Monday.
- `output/market_analysis.json`: Nifty 50, Bank Nifty and Nifty Midcap 50 trends; Nifty 500 advance/decline; and equal-weight 5-session performance by NSE Industry. Industry results are sector proxies, not official sector-index returns.
- `output/backtest_summary.json` and `output/backtest_trades.csv`: historical performance when the backtest has been run.

## Rules

Daily close above EMA 20 and EMA 50; RSI(14) from 55 through 68; daily volume at least 1.5 times the **previous** 20 sessions' average; close above the **previous** 10-session high; 10-session return better than the Nifty 50 over matching dates; and MACD(12,26,9) crossing above signal today **or** a positive, rising histogram. RSI above 70 is rejected for fresh entry.

The indicative entry is the latest close. Stop is that day's low; risk must be positive and no more than 8% of entry. Target = entry + 2 × risk. If the prior 60-session high lies between entry and target, the setup fails the 1:2 room check. Recalculate all levels if actual entry differs from the close.

The selected stock panel also shows a reference entry zone (previous 10-session high to signal close), target 1 at 1R, target 2 at 2R, and technical confirmations. The trade calculator defaults to ₹30,000 and accepts cash, entry, stop, target, risk percentage and capital allocation. Quantity is limited by both estimated stop-side net risk and cash allocation, including entry costs. Its planned loss and potential profit use illustrative **15 basis points of charges per side** and **10 basis points of slippage per side**. A gap through the stop can exceed the planned loss. The gross 2R target can produce a lower net risk/reward ratio after costs.

The screener rejects incomplete provider runs below **90% of the configured Nifty 500 universe** and retains the prior files. Missing symbols are retried in small batches. Historical files from before this quality gate are displayed as unverified until a successful end-of-day scan. The UI shows fetch coverage, data date, freshness, failed scan status and progress. Do not use a historical shortlist as a current trade signal. New picks additionally require at least ₹1 crore average daily traded value over the prior 20 sessions. A shared file lock prevents CLI and dashboard scans from overlapping. If the benchmark has no new completed candle, the scheduled CLI scan skips the day; this also covers exchange holidays without inventing a trading session.

## Score out of 100

| Component | Maximum | Points |
| --- | ---: | --- |
| Trend | 20 | 10 per EMA below price |
| RSI | 15 | 15 for 58–65; 12 for 55–68; 6 for 50–54.9 |
| Volume | 20 | 15 at 1.5×, increasing to 20 at 2.5×; 8 at 1.2–1.49× |
| Breakout | 20 | 15 immediately above prior 10-day high, increasing to 20 at 1% above; 8 within 1% below |
| Relative strength | 15 | 10 for positive excess 10-day return, increasing to 15 at +3 percentage points; 5 at −1 to 0 points |
| MACD | 10 | 10 for crossover; 8 for positive rising histogram; 4 for positive but falling histogram |

`Strong candidate` requires **all six bullish conditions**, valid risk setup and score ≥80. `Watchlist` is 70–79 with RSI ≤70. An 80+ score with a missing condition or failed risk check is marked `Incomplete setup`; it cannot be picked. Other stocks are `Reject`. Eligible ties are broken by relative strength, volume expansion, then symbol.

## Automatic daily scan on Windows

The scheduled scan runs Monday–Friday at **5:00 PM India time**. It refreshes the scorecard while preserving the week's top 10. `run_daily.ps1` is also available for a local Windows Task Scheduler setup and writes `output/last_run.log`. The PC must be on and connected to the internet.

## Backtest

From the dashboard, set starting capital (for example ₹10,000–₹50,000), weeks, charges and slippage, then run the backtest. Or use:

```powershell
.\.venv\Scripts\python.exe backtest.py --weeks 52 --capital 25000 --charges-bps 15 --slippage-bps 10
```

The model screens at each week's last trading close using only prior candles, selects the highest-ranked eligible stock, enters at the next session open, and exits at the stop, 2R target, or fifth session close. It sizes one cash trade per week at a planned 1% risk **including estimated stop-side charges and slippage**. A gap through the stop can still exceed that budget. If stop and target both occur within one daily bar, it assumes the stop hits first. Net returns subtract estimated charges and slippage. Win rate, average profit/loss, profit factor and drawdown use net closed trades. **Limits:** the historical universe uses today's Nifty 500 members, causing survivorship bias; adjusted Yahoo daily bars do not reveal intraday order sequence; closed-trade drawdown omits intratrade swings. The backtest is a diagnostic, not a validated forecast.

FastAPI serves locally on `127.0.0.1`. API endpoints: `GET /api/data`, `POST /api/scan` (starts a background job), `GET /api/scan` (progress), `GET/POST /api/backtest`, `GET /api/chart/{symbol}`, `POST /api/watchlist`, `DELETE /api/watchlist/{symbol}`, and CSV downloads under `/api/download/{top10|scores|trades}`; interactive API docs are at `/api/docs`.

New persistent files are `output/scan_status.json`, `scan_attempt.json`, `scan_history.jsonl`, `signals.jsonl`, `signal_outcomes.jsonl`, and `watchlist.json`. The original CSVs and JSON remain. Signal records are append only; later scans append target, stop, expiry or invalid next-open outcomes to a separate event file. The event and watchlist sections show no verified results until a quality-approved scan runs. The chart uses verified cached SQLite candles when available, otherwise downloads one-year daily history, and excludes an unfinished current session. If the provider fails, the chart states that data is unavailable.

The refreshed 52-week backtest (₹30,000 starting capital, 15 bps charges and 10 bps slippage per side) reports **37 trades, 29.73% win rate, profit factor 0.50 and −10.00% net return**. The same interval's Nifty 50 close-to-close benchmark was −1.54%; the unchanged strategy's chronological second half was −3.71% across 18 trades. The strategy is not validated as profitable. New backtests refuse runs with less than 90% symbol history coverage. These checks do not remove the current-constituent survivorship bias or establish a true point-in-time universe.

## 95+ basket research

The basket planner selects up to five eligible weekly shortlisted stocks scoring at least 95. Capital, position count, allocation per stock and **total basket risk** are editable; the initial five-position layout uses 20% allocation per stock. Quantity respects both the allocation and planned-risk limits. The table includes each stock's reference entry, stop, 2R target, estimated net break-even sell price, shares, cash committed, stop loss and target profit. The three-target/two-stop amount is a **scenario** using the least favourable assignment of two stops among five positions, after estimated costs. It is shown only when five positions qualify. No fixed 10% profit target or 5% loss probability is assumed.

The separate basket backtest enters up to five 95+ stocks at the next session open each week and reports combined weekly P&L. The **risk-matched 1% total portfolio risk** 52-week run at ₹30,000 and 20% per-stock capital cap made **53 trades, 15 net winners, 38 net losers, 29 active basket weeks and −2.96% net return**. Its chronological second half returned −1.32% across 27 trades. This is the current `output/basket_backtest_summary.json` and trade CSV. The earlier 1%-per-trade run produced 73 trades and −15.26% net return and is archived in `output/basket_per_trade_risk_20261123/`. A 10% allocation sensitivity run returned −7.33% under the older sizing assumption. The app labels the basket **research only**. A 95/100 technical score is not a 95% chance of profit.

Nifty 500 symbols come from [NSE](https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv). The daily OHLCV and Nifty 50 series come from Yahoo Finance through `yfinance`; some NSE tickers may be missing or delayed. The output records the data date. Verify live quotes, liquidity, and events before trading. A high score does not imply a high probability of a rise.

## Persistent weekly portfolio research

`database.py` maintains schema versions 1–4 in local PostgreSQL. The existing SQLite research records were copied to PostgreSQL after a consistent backup; SQLite remains available for isolated tests and recovery. Existing CSV, JSON and JSONL files are imported as **unverified legacy records** and retained. Verified daily scans transactionally store the scan, its technical results, adjusted OHLCV, market snapshot, original signals and an immutable week/version portfolio. Later simulated outcomes live in a separate table; original signal and portfolio inputs never change. The database has uniqueness constraints for symbol/date candles, scan/date/version, and position/portfolio, with foreign keys and indexes. Paper and manual trades are separate from backtest trades.

The optimizer uses only completed history up to the signal date. It requires eligible stocks above the configured score, sufficient non-overlapping trailing five-session samples, volatility under the cap, net 1:2 reward after estimated costs, positive trailing net return, available three-index/breadth market regime, cash sizing, sector and correlation limits. It searches candidate combinations for net return adjusted for downside, volatility and correlation. Neutral markets halve the risk budget and allow at most three positions; bearish or unavailable regimes produce `NO TRADE`. It may choose fewer than five positions or none. Trailing unconditional returns are research estimates, not stock-specific forecasts. A strong label additionally requires explicitly recorded independent out-of-sample portfolio validation, which the saved backtests have not established.

The current version-7 52-week constrained backtest at ₹30,000 and 1% total planned risk generated **zero executed trades**. The diagnostics show 43 weeks with 95+ score candidates: 25 had no stock pass individual history/risk/cost/volatility filters, 6 lacked a positive risk-adjusted trailing combination, and 12 failed the market regime/data gate. Individual rejection counts overlap across weeks. There is no optimized-strategy win rate or return estimate from zero trades. The risk-matched score-only baseline on the same period lost 2.96% net; zero trades avoided those realized baseline losses but do not prove an improved profitable strategy. Both runs share period, capital, cost and risk assumptions, but the optimized plan requires net 2R while the baseline exits at gross 2R, so exit rules are not fully identical.

The backtest tab also compares the five requested portfolio variants over that same saved period and input settings:

| Variant | Trades | Net return | Validation-half net return |
| --- | ---: | ---: | ---: |
| Top-score basket | 53 | −2.96% | −1.32% |
| Equal capital slot, risk capped | 0 | Not estimable | Not estimable |
| Inverse-ATR risk weighted | 50 | −3.52% | −1.79% |
| Diversified by industry/correlation | 53 | −2.96% | −1.32% |
| Bullish-regime filtered | 19 | −0.11% | −0.51% |
| Constrained optimizer | 0 | Not estimable | Not estimable |

The equal-capital variant requires a full integer-share cash slot within its risk budget; none fit. Diversification did not change the sparse basket selections. A small negative regime-filtered result is still negative; no variant has established profitable out-of-sample performance. All use the current Nifty 500 universe, so survivorship bias remains.

The React dashboard adds portfolio builder, weekly comparison, score-band analytics, paper/manual trade history, and versioned settings. Weekly comparison reads each immutable portfolio's original scan shortlist even when the approved portfolio contains zero trades. It compares symbols and scores across distinct weeks, and labels observed post-scan close-to-close movement as pending until five subsequent completed sessions exist. This movement is before costs and is never presented as an executed trade or portfolio return. The stock detail panel shows trailing 3/5-session statistics only after enough database candles exist. The optimizer currently uses NSE Industry as a sector proxy and has no corporate-event feed. Yahoo's current Nifty 500 list causes survivorship bias in historical tests; point-in-time constituents, delisting history and corporate-event calendars require an additional licensed or archival source. Estimated flat 15 bps charges and 10 bps slippage per side are research assumptions, not a broker contract note. A separate [Zerodha delivery-fee reference](https://www.zerodha.com/charges) in the stock calculator breaks out brokerage, STT, exchange, SEBI/IPFT, GST, stamp and DP charges for illustration; it is **not** mixed into the generic portfolio/backtest cost assumptions until a broker profile is selected. Do not interpret results as validated low risk.

Weekly review opens the latest completed saved week and offers saved weeks within the last six calendar months. Daily scans remain scheduled on weekdays after close; each verified weekly snapshot is preserved. Approved buy setups and their reference-level outcomes are counted separately from 95+ research signals. Weeks without an actual saved scan are not fabricated.

The daily 95+ timeline and **Candidate target and stop review** use the same stock-and-signal-date records, including later daily scans and repeat appearances of a stock. Each record shows its candle date, actual scan timestamp, scanner eligibility, portfolio approval, saved levels, and whether 1R, 2R or stop was reached. The latest verified daily 95+ names appear above the archive selector, while saved weekly signal lists are sorted newest first. Levels are checked against up to five completed daily OHLCV candles **after the scan actually became available**, so a prepublication price move cannot be credited. A future weekday without a confirmed candle is labelled tentative; it is not an automatic Buy date. Results remain pending while fewer than five later candles are available. If five verified market sessions have passed but the stock candles are missing, the result is marked as a data gap; after 15 calendar days without enough verified sessions it is marked as stale data. Neither missing-data status counts as a target or stop result. Results can also be unclear when stop and target touch in one daily candle. A 2R hit also counts as 1R, and a later stop may count too. These are theoretical level observations, never broker fills or net trade returns. The archive API is `/api/weekly-review?week=YYYY-MM-DD`.

The Portfolio builder now opens with a **weekly candidate review** based on the latest completed Friday-close scan. It shows each shortlisted stock's score, reference entry zone, stop, 1R/2R levels, non-overlapping historical five-session average and positive-return frequency, along with its portfolio selection or rejection reason. This watchlist is separate from the constrained portfolio decision. If no setup passes, the approved portfolio remains `NO TRADE`; past positive frequency and displayed targets are not next-week promises.

The first page, **Trading dashboard**, is for someone who only knows Buy and Sell. It shows a current approved Buy card with entry-review date, buy zone, stop-loss, target and quantity when the portfolio and latest daily checks permit one. Otherwise it explicitly says no approved entry and explains the portfolio rejection and saved backtest evidence; unapproved research candidates are collapsed separately. It also shows the status of manually recorded holdings. After buying through a broker, the user records the actual buy price, shares, stop-loss and target in **My holdings** (or uses the `I already bought this` button on an available setup). Each verified after-close scan writes a dated `HOLD`, `EXIT_ALERT`, `CHECK_EXECUTION`, `DATA_PENDING` or `PLAN_MISSING` review. Exit alerts fire when the saved stop or target is touched, when the trend reverses below both EMAs with bearish MACD, or after five completed sessions. If stop and target both occur in one daily candle, the app asks the user to check broker execution because their order is unknown. The app has no live broker connection, never places a buy or sell order, and does not show a fresh `HOLD` while scan data is old. Detailed technical pages remain available.

The **Signal accuracy** page calls `/api/signal-accuracy`. It counts the first verified 95+ signal for each stock and saved selection week once, and separates all research signals, scanner-eligible signals and approved Buy setups. It lists the original scan date and publication time, saved levels, 1R/2R/stop outcome and pending or missing-data cases. The observed 1R-first rate is hidden until at least 30 outcomes resolve. A separate executed basket backtest card shows net return after estimated costs and its validation segment. Reference-level touches are not executed trades or realized P&L.

The Trading dashboard shows a compact accuracy summary directly below the Buy and open-position cards. It displays saved 95+ stock-week signals, resolved and pending reviews, 1R/2R/stop counts, approved Buy count, and a separate executed-backtest win rate and net/validation returns. The signal success percentage remains hidden until 30 resolved reviews are available. The summary links to the detailed Signal accuracy page.

The dashboard also lists the latest 95+ scores with the specific scanner blockers. A high technical score can still fail the separate risk check: the stop may be over 8% below entry, or an older 60-session high may obstruct the proposed 1:2 target. These cases remain research signals, not approved Buy instructions. The saved weekly portfolio applies additional historical return, cost, volatility, correlation and capital checks. A positive score alone cannot bypass those checks.

Before showing a new Buy card, the app also checks that the weekly pick still passes the **latest daily scan**. A stop or target touch, failed eligibility, missing candle, close outside the saved buy zone or bearish reversal withdraws that new-entry card. An exit alert on a recorded open holding remains visible on later days until the user records the actual sale. The API disables browser caching for dynamic data so a new scan does not leave an old Buy/Hold view on screen.

Stock charts reuse matching verified OHLCV from PostgreSQL instead of downloading the same one-year history again. `reprocess_saved.py` can build a **new** strategy-version portfolio from the last verified scorecard, market snapshot and stored candidate candles after a logic fix; it backs up the active PostgreSQL database and refuses to overwrite an existing same-version weekly snapshot. Normal daily scans still fetch fresh provider history and skip a date already scanned. A missed completed session can be scanned the next morning; today's potentially unfinished candle is excluded before 4 PM IST. Yahoo may publish a stock candle before the corresponding Nifty index candle, or show zero volume for an unfinished index candle. The scanner aligns all histories to the latest valid Nifty date and labels an older date as `awaiting_scan`; it does not invent a current-day signal. On 24 November, a catch-up attempt for 23 November failed the 90% coverage gate because Yahoo supplied only 315/501 matching stock candles; no partial scan replaced the verified 20 November data.

Run the constrained backtest from the dashboard or CLI:

```powershell
.\.venv\Scripts\python.exe backtest.py --mode optimized --weeks 52 --capital 30000 --allocation-pct 20 --max-positions 5 --minimum-score 95 --portfolio-risk-pct 1
.\.venv\Scripts\python.exe -m unittest discover -v
cd frontend
node --test src/basketMath.test.js
npm run build
```

PostgreSQL backup while FastAPI and the scheduled scanner are stopped (see `DATABASE.md` for restore procedure):

```powershell
.\.venv\Scripts\python.exe -c "from postgres_database import backup; print(backup())"
```

The API adds `/api/portfolio`, `/api/weekly-comparison`, `/api/strategy-analytics`, `/api/stock-history/{symbol}`, `/api/trade-history`, and `/api/settings`. The scheduled scan script is `run_daily.ps1`; `register_daily_task.ps1` registers a weekday 5 PM local-time Windows task that can run on battery. If the completed benchmark candle has not appeared, the task retries up to four more times at ten-minute intervals; no stale result replaces the last verified scan. The machine must be set to India time, awake and online. Yahoo can report zero volume for a completed Nifty index bar; the scanner accepts its valid OHLC after close while still requiring positive volume for every stock. Each verified scan adds completed daily candles, refreshes open-position exit reviews and advances weekly shortlist level checks. A dashboard left open refreshes saved results every two minutes while visible and when the tab becomes visible again; this does not trigger another market scan. Automatic portfolio creation runs as part of each verified scan and does not place orders. No Zerodha or Upstox credentials are needed for the current free-data phase.
