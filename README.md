# NSE Swing Scanner

Local NSE cash-equity research dashboard built with FastAPI, React, and PostgreSQL. It scans completed daily candles, ranks technical setups, builds a risk-constrained weekly portfolio, reviews saved signals, and tracks manually recorded holdings. The dashboard separates technical candidates from approved trade setups and displays `NO TRADE` when its checks fail. It does not place broker orders or guarantee returns.

## What is included

- Daily Nifty 500 scan using free Yahoo Finance OHLCV data, with scan quality and freshness checks.
- Transparent 100-point trend, RSI, volume, breakout, relative-strength, and MACD score.
- Weekly portfolio selection with capital, stop-risk, sector, correlation, liquidity, and historical-return filters.
- Beginner trading dashboard with entry, stop, target, quantity, and dated position alerts when an approved setup exists.
- Detailed stock analysis, market overview, signal accuracy, weekly comparison, and backtesting.
- Versioned PostgreSQL schema, saved scans and signals, immutable weekly selections, and separate paper/manual trade history.

**Current strategy status:** A high score alone is not a Buy instruction. Run your own verified scans and backtests before relying on a result. Free data lacks a point-in-time historical constituent archive and a corporate-event calendar.

## Historical data on a fresh clone

This public repository contains the application code, PostgreSQL schema, and tests. It does **not** include the maintainer's local database, downloaded market candles, old scans, stock recommendations, weekly portfolios, recorded trades, or backtest results. A new clone starts with empty history; the accuracy and weekly comparison views need saved scans before they can show meaningful results. Running the first scan does not recreate past recommendations or prove past performance. Test reports in the repository are software checks, not historical trading results.

## Dashboard pages and use cases

Use the left sidebar to move between pages. The same pages are available from the mobile page selector. The header shows the **last verified data date**; it is the completed market session used for the scan, not a live quote. **Run fresh scan** starts a manual scan. A cloned installation does not automatically have the original PC's scheduler installed.

| Page | What it shows | When to use it |
| --- | --- | --- |
| **Trading dashboard** | Today's approved entry status, the reason for `NO TRADE`, entry zone/stop/target/quantity when a setup is approved, and Hold/Exit alerts for holdings you recorded. It also explains why high-scoring research candidates were rejected. | Start here after the market close. Check the scan date and whether an approved setup exists. If you already bought a stock, check its latest completed-session exit review. |
| **Bullish stocks** | Up to ten weekly technical candidates, a searchable/filterable scorecard, score breakdown, indicator checks, historical chart, and a single-stock trade calculator. A CSV of the top ten is available. | Investigate *why* a stock scored well. The calculator lets you change capital, entry, stop and target to estimate shares and planned risk; its default reference close is not a live executable buy price. A candidate is not automatically an approved Buy setup. |
| **Portfolio builder** | Why shortlist stocks were or were not selected, the saved weekly portfolio, position sizes, capital allocation, planned risk, sector exposure, and an illustrative basket scenario. | Check whether several stocks can fit the shared capital and risk budget. The engine can select fewer than five positions or `NO TRADE` when the constraints fail. Scenario returns are not forecasts. |
| **Weekly comparison** | Saved selection weeks from the last six months, approved positions, a daily 95+ score timeline, scan availability dates, and later 1:1/1:2/stop level reviews. | Review a specific past week and distinguish an approved setup from a high-score research signal. Current, incomplete weeks are labelled. Level touches do not prove an order was filled. |
| **Signal accuracy** | Separate records for all 95+ research signals, scanner-eligible signals, and approved Buy setups; stock-by-stock dates, saved levels, observed outcomes and sample counts. | Audit the tool's historical calls. Filter by week and group before interpreting a rate. An observed 1:1 touch rate is not a future win probability or realized trading profit; insufficient samples are labelled. |
| **Market analysis** | Nifty 50, Bank Nifty and Nifty Midcap 50 trends; advance/decline breadth; and strongest/weakest sector groups with data-coverage warnings. | Check the broader market context and whether missing index or breadth data makes a market conclusion unreliable. |
| **Backtesting** | Historical simulations for a top-stock method and several basket methods, with net return, win rate, profit factor, drawdown, holding period and comparison of execution assumptions. | Test a strategy configuration on saved/available history. Simulated fills, charges and slippage are assumptions; a positive in-sample result is not proof of future profitability. |
| **Strategy analytics** | Weekly portfolio consistency, score-band results, validation sample sizes, intervals and missing-evidence notices. | See whether the strategy has enough historical evidence to support a claim. The screen does not automatically change scoring weights. |
| **My holdings** | Manually recorded actual buys and separate paper trades, including buy date/price, quantity, stop, target, daily review, exit and net P&L. | After placing a broker order, record the *actual fill* here so later scans can review it. Use **I sold this** to enter the actual exit and costs. Saving a holding in the app does not send an order to a broker. |
| **Research log** | Local watchlist, recent saved signal outcomes and scan history with fetch coverage or failure details. | Follow symbols and diagnose missing or failed scan results. Adding a watchlist symbol does not approve a trade. |
| **Settings** | PostgreSQL connection and record counts, capital and portfolio risk limits, stock/sector/correlation limits, score threshold, volatility limit, sample requirement, and cost assumptions. | Configure future scans. Saving creates a new strategy version; previously saved weekly decisions remain unchanged. |

### Simple daily workflow

1. After the NSE close, open **Trading dashboard** and check the last verified scan date. If needed, use **Run fresh scan** and wait for completion.
2. Read **New trade setups**. If it says `No approved entries` or `NO TRADE`, the current saved analysis has no approved new buy. A 95+/100 score elsewhere is technical points, not a 95% chance of profit.
3. If an approved setup is shown, review its dated entry zone, stop, target and quantity. Confirm the current broker quote and place any order in your broker account; the app has no live execution connection.
4. Record the actual fill in **My holdings**. Keep the broker stop-loss active and check the dashboard's daily Hold/Exit review after later completed sessions. A price gap can exceed planned stop risk.
5. Use **Weekly comparison** and **Signal accuracy** to audit past decisions. Use **Bullish stocks**, **Portfolio builder**, **Backtesting** and **Strategy analytics** for the technical explanation and research evidence.

## Requirements

- Python 3.12 and Node.js with npm.
- Local PostgreSQL with a user permitted to create a database, or an already created empty database.
- Internet access for the first market scan.

## Fresh setup on Windows PowerShell

```powershell
git clone https://github.com/yatinp001/nse-swing-scanner.git
cd nse-swing-scanner
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env.local
```

Edit `.env.local` with **your own** PostgreSQL password and database name. The file is ignored by Git. The default database name is `NSE_SCANNER`.

Create the empty database and all tables using the versioned application migrations:

```powershell
.\.venv\Scripts\python.exe migrate_to_postgres.py --create-only
cd frontend
npm ci
npm run build
cd ..
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). A fresh installation starts with an empty research database. In another PowerShell window, run the first full scan:

```powershell
cd nse-swing-scanner
.\.venv\Scripts\python.exe screener.py
```

You can also use **Run fresh scan** in the dashboard after starting the API. A scan depends on the free provider and will not create a current signal if completed candles or sufficient coverage are unavailable.

### Enable automatic scans on Windows

Cloning and starting the app does **not** install an automatic task. After the Python environment, `.env.local` and PostgreSQL are working, register this PC's weekday scan once from the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\register_daily_task.ps1
Get-ScheduledTask -TaskName 'NSE Weekly Bullish Scanner'
```

The task uses `run_daily.ps1` and runs at **5:00 PM in the PC's local time zone**, Monday–Friday. Set the PC to India Standard Time if you want 5:00 PM IST. The PC must be awake, online, and able to reach its PostgreSQL database; FastAPI and Vite do not need to be open. The script writes `output/last_run.log` and retries when the completed benchmark candle has not arrived. It cannot invent a missing trading session or an old scan. If task registration is denied, open PowerShell as Administrator and run the command again. On Linux/macOS, configure your own local scheduler to run `screener.py` after the NSE close.

### SQL-only schema option

If you prefer to create the schema with `psql`, use this **instead of** `migrate_to_postgres.py --create-only` on a fresh empty database:

```powershell
createdb -h localhost -U postgres NSE_SCANNER
psql -h localhost -U postgres -d NSE_SCANNER -v ON_ERROR_STOP=1 -f sql/schema.postgres.sql
```

The SQL file is generated from the same versioned migrations as the Python bootstrap. Regenerate it after changing migrations with `python export_postgres_schema.py`. The script assumes the database already exists and is intended for a fresh install. PostgreSQL's `createdb` and `psql` commands may need their installation's `bin` directory on `PATH` on Windows.

### Linux or macOS

Use `python3.12 -m venv .venv`, `.venv/bin/python` in place of `.\.venv\Scripts\python.exe`, and `cp .env.example .env.local`. Then run the same Python, npm, and PostgreSQL commands. Automatic scheduling scripts are Windows-specific; run the scanner with your local scheduler after the NSE close on trading days.

## React development

Keep FastAPI running on port 8000, then in a second terminal:

```powershell
cd frontend
npm run dev
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). Vite proxies `/api` to FastAPI. `npm run build` updates the UI served by FastAPI on port 8000.

## Verify the installation

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/database/status
.\.venv\Scripts\python.exe -m unittest discover -q
cd frontend
node --test src/*.test.js
npm run build
```

The database-status API should report `PostgreSQL`, the configured database, and the schema version. Python tests use isolated SQLite databases for most checks; the PostgreSQL adapter test runs when `.env.local` points to an available local database.

## Data and safety

`.env.local`, virtual environments, downloaded candles, scans, database files, dumps, logs, screenshots, and built assets are excluded from Git. Clone users must supply their own PostgreSQL credentials and generate their own market history. Do not copy someone else's database or treat a 95/100 technical score as a 95% success probability. Stop-loss execution can differ from the saved level, especially after a gap.

See [database structure and backup instructions](DATABASE.md), [implementation and limitations](IMPLEMENTATION_REPORT.md), and [earlier project history](docs/PROJECT_HISTORY.md).
