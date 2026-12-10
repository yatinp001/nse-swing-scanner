# NSE Swing Scanner

Local NSE cash-equity research dashboard built with FastAPI, React, and PostgreSQL. It scans completed daily candles, ranks technical setups, builds a risk-constrained weekly portfolio, reviews saved signals, and tracks manually recorded holdings. The dashboard separates technical candidates from approved trade setups and displays `NO TRADE` when its checks fail. It does not place broker orders or guarantee returns.

## What is included

- Daily Nifty 500 scan using free Yahoo Finance OHLCV data, with scan quality and freshness checks.
- Transparent 100-point trend, RSI, volume, breakout, relative-strength, and MACD score.
- Weekly portfolio selection with capital, stop-risk, sector, correlation, liquidity, and historical-return filters.
- Beginner trading dashboard with entry, stop, target, quantity, and dated position alerts when an approved setup exists.
- Detailed stock analysis, market overview, signal accuracy, weekly comparison, and backtesting.
- Versioned PostgreSQL schema, saved scans and signals, immutable weekly selections, and separate paper/manual trade history.

**Current strategy status:** A high score alone is not a Buy instruction. Historical tests bundled with this source are documentation only; the database and saved scan results are not distributed. Run your own verified scans and backtests before relying on a result. Free data lacks a point-in-time historical constituent archive and a corporate-event calendar.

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
