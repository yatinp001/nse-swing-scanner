import React, { useEffect, useState } from 'react';

const money = value => value == null ? '—' : `₹${Number(value).toLocaleString('en-IN', { maximumFractionDigits: 2, minimumFractionDigits: 2 })}`;
const pct = value => value == null ? '—' : `${Number(value).toFixed(2)}%`;
const indiaToday = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
const scanTime = value => value ? new Date(value).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' IST' : '—';

export function WeeklySetupReview({ top10 = [], meta = {}, portfolio, settings }) {
  const [history, setHistory] = useState({});
  const asOf = meta.shortlist_data_date ?? meta.data_date;
  const symbols = top10.map(item => item.symbol).join(',');
  useEffect(() => {
    if (!asOf || !symbols) { setHistory({}); return; }
    const controller = new AbortController();
    Promise.all(top10.map(async stock => {
      try {
        const response = await fetch(`/api/stock-history/${encodeURIComponent(stock.symbol)}?as_of=${asOf}`, { signal: controller.signal });
        return [stock.symbol, response.ok ? await response.json() : null];
      } catch { return [stock.symbol, null]; }
    })).then(items => { if (!controller.signal.aborted) setHistory(Object.fromEntries(items)); });
    return () => controller.abort();
  }, [asOf, symbols]);
  const minimum = settings?.config?.minimum_score ?? 95;
  const estimatedRoundTripCost = 2 * ((settings?.config?.charges_bps ?? 15) + (settings?.config?.slippage_bps ?? 10)) / 100;
  const selected = new Set(portfolio?.positions?.map(item => item.symbol) ?? []);
  const rejection = portfolio?.diagnostics?.rejections ?? {};
  return <section className="weekly-review" aria-labelledby="weekly-review-title">
    <div className="section-heading"><div><span className="eyebrow">FRIDAY-CLOSE RESEARCH FOR THIS WEEK</span><h2 id="weekly-review-title">Weekly candidate review</h2>
      <p>Week {portfolio?.week_start ?? meta.selection_week ?? '—'} · Based on completed {asOf ?? 'unavailable'} data. Entry zones are reference levels; confirm the current quote and breakout before considering any order.</p></div><a className="text-link" href="#candidates">Open stock analysis</a></div>
    {meta.shortlist_is_historical && <div className="notice error" role="alert">NO VERIFIED CURRENT TRADE SIGNAL. Latest daily update is {String(meta.freshness ?? 'unavailable').replaceAll('_', ' ')}. These are saved weekly candidates, not a fresh current-session buy signal.</div>}
    {top10.length ? <div className="table-wrap"><table><thead><tr><th>Stock</th><th>Score</th><th>Entry zone</th><th>Stop</th><th>Target 1 / 2</th><th>Past 5D average</th><th>Past positive 5D</th><th>Portfolio decision</th></tr></thead><tbody>{top10.map(stock => {
      const stats = history[stock.symbol];
      const reason = rejection[stock.symbol];
      const decision = selected.has(stock.symbol) ? 'Selected research setup' : Number(stock.score) < minimum ? `Below ${minimum} portfolio score` : reason === 'Trailing expected net return non-positive' && stats?.status === 'sufficient' ? `Past 5D average ${pct(stats.average_5d_pct)} below ~${pct(estimatedRoundTripCost)} round-trip costs` : reason ?? 'Portfolio risk / combination gate';
      return <tr key={stock.symbol}><td><strong>{stock.symbol}</strong><small className="company-name">{stock.company ?? stock.industry ?? 'NSE equity'}</small></td><td>{Number(stock.score).toFixed(1)}</td><td>{money(stock.entry_zone_low)}–{money(stock.entry_zone_high)}</td><td>{money(stock.stop)}</td><td>{money(stock.target_1r)} / {money(stock.target_2r)}</td><td>{stats?.status === 'sufficient' ? pct(stats.average_5d_pct) : 'Insufficient data'}</td><td>{stats?.status === 'sufficient' ? `${pct(stats.positive_5d_pct)} · ${stats.sample_size} samples` : '—'}</td><td><span className={`review-decision ${selected.has(stock.symbol) ? 'selected' : ''}`}>{decision}</span></td></tr>;
    })}</tbody></table></div> : <div className="empty">No weekly candidates met the scanner rules.</div>}
    <p className="fine-print">Past 5D figures use non-overlapping historical windows for each stock, without conditioning on today's score. They are not next-week probabilities. The plan exits at stop, target or the configured 3–5-session limit; a gap can exceed planned loss. A listed target does not imply it will be reached.</p>
  </section>;
}

export function WeeklyPortfolioBuilder({ portfolio, settings }) {
  const config = settings?.config ?? {};
  return <section className="portfolio-section" id="weekly-portfolio"><div className="section-heading"><div><span className="eyebrow">CONSTRAINED PORTFOLIO RESEARCH</span><h2>Weekly portfolio builder</h2><p>Portfolio selection uses historical downside, volatility, correlation, sector and total risk constraints. Original weekly snapshots stay immutable.</p></div></div>
    {!portfolio ? <div className="empty">NO TRADE · No verified portfolio has been generated yet.</div> : <>
      <div className={`portfolio-status ${portfolio.classification?.includes('STRONG') ? 'positive' : 'caution'}`}><b>{portfolio.classification}</b><span>Week {portfolio.week_start} · {portfolio.status.replaceAll('_',' ')} · Strategy version {portfolio.strategy_version}</span></div>
      {portfolio.classification === 'NO TRADE' && <div className="notice">{portfolio.diagnostics?.reason ?? 'No combination passed the current constraints.'} {portfolio.diagnostics?.exposure_adjustment ?? ''} {Object.entries(portfolio.diagnostics?.rejections ?? {}).map(([symbol, reason]) => `${symbol}: ${reason}`).join(' · ')}</div>}
      {portfolio.status === 'historical_unverified' && <div className="notice error">Imported legacy shortlist. It has no verified data coverage or executable portfolio sizing.</div>}
      <div className="basket-summary"><div><span>Selected positions</span><strong>{portfolio.selected_count}</strong></div><div><span>Portfolio capital</span><strong>{money(portfolio.capital)}</strong></div><div><span>Cash allocated</span><strong>{money(portfolio.allocated_capital)}</strong></div><div><span>Planned portfolio risk</span><strong>{money(portfolio.planned_risk)}</strong></div><div><span>Market regime</span><strong>{portfolio.market_regime ?? 'Unavailable'}</strong></div></div>
      <p className="fine-print">Configured total planned risk cap: {pct(config.max_portfolio_risk_pct)} of capital · Max {config.max_positions ?? '—'} positions · Max {pct(config.max_sector_exposure_pct)} per sector proxy · Pairwise correlation limit {config.max_correlation ?? '—'}. Expected return {pct(portfolio.expected_return_pct)} and expected downside {pct(portfolio.expected_downside_pct)} are trailing estimates, not forecasts. Corporate event feed is unavailable.</p>
      <div className="table-wrap"><table><thead><tr><th>Rank</th><th>Stock</th><th>Score</th><th>Entry reference</th><th>Stop</th><th>Target 2</th><th>Shares</th><th>Investment</th><th>Planned loss</th><th>Sector proxy</th><th>Historical 5D estimate</th></tr></thead><tbody>{portfolio.positions?.length ? portfolio.positions.map(item => <tr key={item.symbol}><td>{item.rank}</td><td>{item.symbol}</td><td>{item.score}</td><td>{money(item.entry_reference)}</td><td>{money(item.stop)}</td><td>{money(item.target2)}</td><td>{item.quantity}</td><td>{money(item.investment)}</td><td>{money(item.planned_risk)}</td><td>{item.sector ?? 'Unknown'}</td><td>{pct(item.expected_return_pct)}</td></tr>) : <tr><td colSpan="11">NO TRADE · No combination passed the verified constraints.</td></tr>}</tbody></table></div>
    </>}
  </section>;
}

function levelMark(review, flag, dateKey) {
  if (review?.[flag]) return `Hit · ${review[dateKey]}`;
  if (review?.status === 'AMBIGUOUS_SAME_CANDLE') return `Unclear · ${review.ambiguous_date}`;
  if (['DATA_GAP', 'STALE_DATA'].includes(review?.status)) return 'Data missing';
  if (['PENDING', 'TARGET_1R_PENDING'].includes(review?.status)) return 'Pending';
  if (review?.status === 'LEVELS_UNAVAILABLE') return 'Unavailable';
  return 'Not hit';
}

function levelTone(review, flag) {
  if (review?.[flag]) return flag === 'hit_stop' ? 'stop' : 'target';
  if (review?.status === 'AMBIGUOUS_SAME_CANDLE') return 'unclear';
  if (['DATA_GAP', 'STALE_DATA'].includes(review?.status)) return 'unclear';
  if (['PENDING', 'TARGET_1R_PENDING'].includes(review?.status)) return 'pending';
  return 'miss';
}

function levelOutcome(review) {
  return ({ STOP_FIRST: 'Stop hit first', STOP_AFTER_1R: '1R hit, then stop',
    TARGET_2R: '2R target hit', TARGET_1R_ONLY: '1R hit; 2R not hit',
    TARGET_1R_PENDING: '1R hit; outcome pending', NO_LEVEL_HIT: 'No level hit in five sessions',
    AMBIGUOUS_SAME_CANDLE: 'Stop and target in one candle; order unknown',
    LEVELS_UNAVAILABLE: 'Saved levels unavailable', PENDING: 'Awaiting completed candles',
    DATA_GAP: 'Stock candles missing after five verified market sessions',
    STALE_DATA: 'Scan data is old; outcome cannot be confirmed' })[review?.status] ?? 'Unavailable';
}

function WeeklyLevelReview({ title, weekStart, signals = [], outcomes = {} }) {
  const stocks = signals;
  return <article className="log-card weekly-level-card"><h3>{title}</h3>
    {weekStart ? <><p className="weekly-level-summary">Selection week {weekStart} · <b>{outcomes.total ?? 0} dated 95+ signals</b> · {outcomes.eligible ?? 0} passed scanner filters · {outcomes.hit_1r ?? 0} reached 1:1 · {outcomes.hit_2r ?? 0} reached 1:2 · {outcomes.hit_stop ?? 0} hit stop-loss{outcomes.pending ? ` · ${outcomes.pending} pending` : ''}{outcomes.data_gap || outcomes.stale_data ? ` · ${(outcomes.data_gap ?? 0) + (outcomes.stale_data ?? 0)} missing data` : ''}{outcomes.ambiguous ? ` · ${outcomes.ambiguous} unclear` : ''}</p>
      <div className="weekly-level-stocks">{stocks.length ? stocks.map(stock => <div className="weekly-level-stock" key={`${stock.trading_date}-${stock.symbol}`}>
        <div className="weekly-level-stock-heading"><b>{stock.symbol} <small>· {stock.trading_date}</small></b><span>Score {Number(stock.score).toFixed(1)}/100 · Scan available {scanTime(stock.scan_timestamp)}</span></div>
        <p className="weekly-signal-eligibility">{stock.approved_for_week ? 'Approved weekly setup' : stock.eligible ? 'Scanner eligible · no portfolio Buy approval' : '95+ score only · scanner filters failed'}</p>
        <div className="weekly-simple-statuses">{[['1:1 target', 'hit_1r', 'hit_1r_date'], ['1:2 target', 'hit_2r', 'hit_2r_date'], ['Stop-loss', 'hit_stop', 'hit_stop_date']].map(([label, flag, dateKey]) => <div key={label}><span>{label}</span><b className={`level-chip ${levelTone(stock.level_review, flag)}`}>{levelMark(stock.level_review, flag, dateKey)}</b></div>)}</div>
        <div className="weekly-simple-outcome"><b>{levelOutcome(stock.level_review)}</b><small>{stock.level_review?.observed_sessions ?? 0}/5 completed candles{['PENDING', 'TARGET_1R_PENDING'].includes(stock.level_review?.status) ? ` · ${5 - (stock.level_review?.observed_sessions ?? 0)} more needed` : ''}</small></div>
        <details className="weekly-level-details"><summary>View saved prices</summary><div className="weekly-plan-levels"><span>Scan close <b>{money(stock.entry_reference)}</b></span><span>Stop <b>{money(stock.stop)}</b></span><span>1:1 level <b>{money(stock.target1)}</b></span><span>1:2 level <b>{money(stock.target2)}</b></span></div><p className="weekly-high-note">Highest high in the later saved candles: {stock.highest_observed_high == null ? 'Pending' : `${money(stock.highest_observed_high)} on ${stock.highest_observed_date}`}.</p></details>
      </div>) : <p className="fine-print">No verified daily 95+ signal was saved for this selection week.</p>}</div>
      <p className="fine-print">Each row is one saved stock-and-date signal. A 1:2 hit also counts as a 1:1 hit; a later stop may also count. Daily candles cannot establish the order when stop and target touch on the same day. These level checks include stocks that failed scanner filters and are not executed trades or net profit.</p>
    </> : <p className="fine-print">No saved snapshot for this week.</p>}
  </article>;
}

export function WeeklyComparison({ reviewArchive, analytics, latestScores = [], latestMeta = {} }) {
  const [selectedWeek, setSelectedWeek] = useState('');
  const [loaded, setLoaded] = useState(null);
  const [reviewError, setReviewError] = useState('');
  const availableWeeks = reviewArchive?.weeks ?? [];
  const activeWeek = selectedWeek || reviewArchive?.default_week || '';
  useEffect(() => {
    if (!selectedWeek || selectedWeek === reviewArchive?.default_week) { setLoaded(null); setReviewError(''); return; }
    const controller = new AbortController();
    setLoaded(null); setReviewError('');
    fetch(`/api/weekly-review?week=${encodeURIComponent(selectedWeek)}`, { signal: controller.signal })
      .then(async response => { if (!response.ok) throw Error('Saved week could not be loaded'); return response.json(); })
      .then(result => { if (!controller.signal.aborted) setLoaded(result); })
      .catch(error => { if (!controller.signal.aborted) setReviewError(error.message); });
    return () => controller.abort();
  }, [selectedWeek, reviewArchive?.default_week]);
  const review = selectedWeek && selectedWeek !== reviewArchive?.default_week ? loaded : reviewArchive;
  const portfolio = review?.portfolio;
  const outcomes = review?.approved_outcomes;
  const previous = review?.previous_summary;
  const latestSignals = latestScores.filter(stock => Number(stock.score) >= 95).sort((a, b) => Number(b.score) - Number(a.score) || a.symbol.localeCompare(b.symbol));
  const reviewSignals = [...(review?.daily_95_signals ?? [])].sort((a, b) => b.trading_date.localeCompare(a.trading_date) || Number(b.score) - Number(a.score) || a.symbol.localeCompare(b.symbol));
  const trend = analytics?.weekly_trend ?? [];
  const recent = trend.slice(-16);
  const max = Math.max(1, ...recent.map(item => Math.abs(item.return_pct)));
  return <section className="portfolio-section" id="weekly-comparison"><div className="section-heading"><div><span className="eyebrow">SAVED WEEKLY DECISIONS</span><h2>Weekly review</h2><p>Daily scans continue after market close. Review one saved selection week at a time; the latest completed week opens first.</p></div></div>
    <div className="weekly-latest-panel"><div><span className="eyebrow">LATEST VERIFIED DAILY SCAN</span><h3>{latestMeta.data_date ?? 'No scan yet'} · {latestSignals.length} stocks scored 95+</h3><p>Current research signals appear here first. A 95+ score is not a Buy approval.</p></div><div className="weekly-latest-symbols">{latestSignals.length ? latestSignals.map(stock => <span key={stock.symbol}><b>{stock.symbol}</b> {Number(stock.score).toFixed(1)} · {stock.eligible ? 'Scanner eligible' : 'Filters failed'}</span>) : <span>No 95+ score in the latest saved scan.</span>}</div>{availableWeeks.length > 0 && <button type="button" className="button button-primary" onClick={() => setSelectedWeek(availableWeeks[0])}>Review latest selection week</button>}</div>
    <div className="weekly-review-toolbar"><label htmlFor="review-week">Review week starting</label><select id="review-week" value={activeWeek} onChange={event => setSelectedWeek(event.target.value)} disabled={!availableWeeks.length}>{availableWeeks.length ? availableWeeks.map(week => <option key={week} value={week}>{week}{week === reviewArchive?.current_week_start ? ' · current' : week === reviewArchive?.default_week ? ' · latest completed' : ''}</option>) : <option value="">No saved weeks</option>}</select><span>Saved weeks from the last six months · {availableWeeks.length} available</span></div>
    {reviewError && <div className="notice error" role="alert">{reviewError}</div>}
    {selectedWeek && !review && !reviewError && <p role="status">Loading saved week…</p>}
    {!availableWeeks.length && <div className="empty">No saved weekly scans are available in the last six months. Daily scans will build this archive.</div>}
    {portfolio && <><div className="weekly-review-head"><div><span className="eyebrow">WEEK OF {portfolio.week_start}</span><h3>{portfolio.classification}</h3><p>{review?.is_current_week ? 'This week is still in progress.' : 'Saved weekly decision'} · Market: {portfolio.market_regime ?? 'Unavailable'}</p></div><span>Signal saved {portfolio.created_at?.slice(0, 10) ?? '—'}</span></div>
      <p className="weekly-scan-dates">Verified daily data dates for this selection week: {review?.scan_dates?.join(', ') || 'None saved'}. The weekly plan keeps its original saved levels.</p>
      <div className="weekly-review-kpis"><div><span>Approved buy setups</span><strong>{outcomes?.total ?? 0}</strong></div><div><span>Reached 1:1 first</span><strong>{outcomes?.reached_1r ?? 0}</strong></div><div><span>Stop before 1:1</span><strong>{outcomes?.stop_before_1r ?? 0}</strong></div><div><span>Pending / other</span><strong>{outcomes?.pending_or_other ?? 0}</strong></div></div>
      <p className="fine-print">Only approved portfolio positions count as buy setups. These outcomes check saved reference levels against later daily candles; they do not prove a broker order was placed or a net profit was earned.</p>
      {portfolio.positions?.length ? <div className="weekly-approved-list">{portfolio.positions.map(position => <div key={position.symbol}><b>{position.symbol}</b><span>Score {position.score} · Entry {money(position.entry_reference)} · Stop {money(position.stop)} · 1:1 {money(position.target1)} · 1:2 {money(position.target2)}</span><strong>{levelOutcome(position.level_review)}</strong></div>)}</div> : <div className="notice">No buy setup was approved for this week. Technical candidates below were research signals only.</div>}
      <div className="weekly-level-heading"><h3>Daily 95+ score timeline</h3><p>The data date is when the stock scored 95+. “Scan available” is when this result was actually saved. The next session is an entry review only for an approved setup.</p></div>
      <div className="table-wrap weekly-signal-table"><table><thead><tr><th>Stock</th><th>First 95+ for selection</th><th>Daily score date</th><th>Scan available</th><th>Next session to reassess</th><th>Decision</th></tr></thead><tbody>{reviewSignals.length ? reviewSignals.map(signal => <tr key={`${signal.trading_date}-${signal.symbol}`}><td><b>{signal.symbol}</b><small className="company-name">Score {Number(signal.score).toFixed(1)}/100</small></td><td>{signal.first_95_date_this_week}</td><td>{signal.trading_date}</td><td>{scanTime(signal.scan_timestamp)}</td><td>{signal.entry_review_date ?? 'Unverified'}<small className="company-name">{signal.entry_date_basis === 'observed_session' ? 'Observed next session' : signal.entry_date_basis === 'tentative_weekday' ? 'Tentative weekday · confirm NSE trading day' : 'No later session data'}</small></td><td><span className={`level-chip ${signal.approved_for_week ? 'target' : 'miss'}`}>{signal.approved_for_week ? 'Approved weekly setup' : signal.eligible ? 'Candidate only · no buy approval' : 'Score only · filters failed'}</span></td></tr>) : <tr><td colSpan="6">No verified daily 95+ score was saved for this selection week.</td></tr>}</tbody></table></div>
      <p className="fine-print">An entry review date is not a buy order. A 95+ technical score alone does not approve a trade. Check the latest scan, buy zone, broker quote and holiday calendar before placing any order.</p>
      <div className="weekly-level-heading"><h3>Daily 95+ target and stop review · {review?.daily_95_outcomes?.total ?? 0}</h3><p>Same stock-and-date signals as the timeline above. The locked weekly shortlist remains separate ({portfolio.shortlist_score_95_count ?? 0} stock(s) at 95+). Results use saved levels and completed candles after each scan became available.</p></div>
      <WeeklyLevelReview title="Candidate target and stop review" weekStart={portfolio.week_start} signals={reviewSignals} outcomes={review?.daily_95_outcomes} />
      <div className="weekly-review-compare"><b>Compared with earlier saved week</b>{previous ? <p>Week of {previous.week_start}: {previous.approved_count} approved buy setups and {previous.candidate_count} technical candidates. Selected week: {outcomes?.total ?? 0} approved and {portfolio.shortlist_count ?? 0} candidates.</p> : <p>No earlier saved week available for comparison.</p>}</div>
      <details className="weekly-backtest-trend"><summary>View historical backtest trend</summary><p className="fine-print">Simulated basket returns, separate from saved weekly buy setups.</p>{recent.length ? <div className="weekly-bars">{recent.map(item => <div key={item.week} title={`${item.week}: ${pct(item.return_pct)} · cumulative ${pct(item.cumulative_return_pct)}`}><i style={{ height: `${Math.max(3, Math.abs(item.return_pct) / max * 95)}%` }} className={item.return_pct >= 0 ? 'up' : 'down'} /><small>{item.week.slice(5)}</small></div>)}</div> : <p>INSUFFICIENT HISTORICAL DATA</p>}</details>
    </>}
  </section>;
}

export function StrategyAnalytics({ analytics }) {
  return <section className="portfolio-section" id="strategy-analytics"><div className="section-heading"><div><span className="eyebrow">CHRONOLOGICAL HOLDOUT RESEARCH</span><h2>Strategy analytics</h2><p>{analytics?.method ?? 'Historical evidence will appear after verified scans and backtests.'} This holdout is not an untouched independent validation set.</p></div></div>
    <div className="basket-summary"><div><span>Basket weeks</span><strong>{analytics?.weekly_metrics?.portfolios ?? '—'}</strong></div><div><span>Winning weeks</span><strong>{analytics?.weekly_metrics?.positive_weeks ?? '—'}</strong></div><div><span>Losing weeks</span><strong>{analytics?.weekly_metrics?.negative_weeks ?? '—'}</strong></div><div><span>Longest losing streak</span><strong>{analytics?.weekly_metrics?.longest_losing_streak ?? '—'}</strong></div><div><span>Worst week</span><strong>{pct(analytics?.weekly_metrics?.worst_week_pct)}</strong></div></div>
    <div className="table-wrap"><table><thead><tr><th>Score band</th><th>Validation trades</th><th>Net win rate</th><th>95% interval</th><th>Average net trade return</th><th>Status</th></tr></thead><tbody>{analytics?.score_bands?.map(item => <tr key={item.band}><td>{item.band}</td><td>{item.sample_size}</td><td>{pct(item.net_win_rate_pct)}</td><td>{item.ci95_pct ? `${pct(item.ci95_pct[0])}–${pct(item.ci95_pct[1])}` : '—'}</td><td>{pct(item.average_net_return_pct)}</td><td>{item.status}</td></tr>) ?? <tr><td colSpan="6">INSUFFICIENT HISTORICAL DATA</td></tr>}</tbody></table></div>
    <p className="fine-print">Confidence intervals assume independent executed trades; trades in the same week may be correlated. Indicator and sector effectiveness: {analytics?.indicator_effectiveness ?? 'INSUFFICIENT HISTORICAL DATA'} / {analytics?.sector_effectiveness ?? 'INSUFFICIENT HISTORICAL DATA'}. No automatic scoring-weight changes.</p>
  </section>;
}

export function TradeHistory({ trades = [], refresh }) {
  const [form, setForm] = useState({ symbol: '', trade_type: 'manual', entry_date: indiaToday(), entry_price: '', quantity: '', stop_price: '', target_price: '' });
  const [closing, setClosing] = useState(null);
  const [exit, setExit] = useState({ exit_date: indiaToday(), exit_price: '', charges: '0', slippage: '0' });
  const [error, setError] = useState('');
  async function send(url, body) {
    try {
      const response = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const payload = await response.json();
      if (!response.ok) throw Error(typeof payload.detail === 'string' ? payload.detail : 'Invalid trade details');
      setError(''); setClosing(null); refresh(); return true;
    } catch (failure) { setError(failure.message); return false; }
  }
  return <section className="portfolio-section" id="trade-history"><div className="section-heading"><div><span className="eyebrow">STOCKS YOU BOUGHT</span><h2>My holdings & trade history</h2><p>Record a stock after buying it through your broker. Add your stop-loss and sell target so daily scans can check for exit alerts. Paper trades stay separate from actual trades.</p></div></div>
    <form className="basket-controls" onSubmit={async event => { event.preventDefault(); const saved = await send('/api/trade-history', { ...form, entry_price: Number(form.entry_price), quantity: Number(form.quantity), stop_price: Number(form.stop_price), target_price: Number(form.target_price) }); if (saved) setForm({ symbol: '', trade_type: 'manual', entry_date: indiaToday(), entry_price: '', quantity: '', stop_price: '', target_price: '' }); }}>
      <label>Stock symbol<input value={form.symbol} onChange={event => setForm({ ...form, symbol: event.target.value.toUpperCase() })} required /></label><label>Record type<select value={form.trade_type} onChange={event => setForm({ ...form, trade_type: event.target.value })}><option value="manual">I bought this</option><option value="paper">Paper practice</option></select></label><label>Buy date<input type="date" value={form.entry_date} onChange={event => setForm({ ...form, entry_date: event.target.value })} required /></label><label>Actual buy price<input type="number" min="0.01" step="0.01" value={form.entry_price} onChange={event => setForm({ ...form, entry_price: event.target.value })} required /></label><label>Shares<input type="number" min="1" step="1" value={form.quantity} onChange={event => setForm({ ...form, quantity: event.target.value })} required /></label><label>Stop-loss<input type="number" min="0.01" step="0.01" value={form.stop_price} onChange={event => setForm({ ...form, stop_price: event.target.value })} required /></label><label>Sell target<input type="number" min="0.01" step="0.01" value={form.target_price} onChange={event => setForm({ ...form, target_price: event.target.value })} required /></label><button className="button button-primary" type="submit">Save my holding</button></form>
    {error && <p role="alert" className="input-error">{error}</p>}
    <div className="table-wrap"><table><thead><tr><th>Stock</th><th>Type</th><th>Buy</th><th>Shares</th><th>Stop / target</th><th>Last daily review</th><th>Exit</th><th>Net P&L</th><th>Status</th></tr></thead><tbody>{trades.length ? trades.map(item => <tr key={item.id}><td>{item.symbol}</td><td>{item.trade_type}</td><td>{item.entry_date} · {money(item.entry_price)}</td><td>{item.quantity}</td><td>{money(item.stop_price)} / {money(item.target_price)}</td><td>{item.review_date ? `${item.review_date} · ${item.latest_action?.replaceAll('_',' ')}` : 'New scan pending'}</td><td>{item.exit_date ? `${item.exit_date} · ${money(item.exit_price)}` : '—'}</td><td>{money(item.net_pnl)}</td><td>{item.status === 'open' ? <button type="button" onClick={() => setClosing(item.id)}>I sold this</button> : item.status}</td></tr>) : <tr><td colSpan="9">No paper or actual trades recorded.</td></tr>}</tbody></table></div>
    {closing && <form className="basket-controls" onSubmit={event => { event.preventDefault(); send(`/api/trade-history/${closing}/close`, { exit_date: exit.exit_date, exit_price: Number(exit.exit_price), charges: Number(exit.charges), slippage: Number(exit.slippage) }); }}><label>Exit date<input type="date" value={exit.exit_date} onChange={event => setExit({ ...exit, exit_date: event.target.value })} /></label><label>Exit price<input type="number" min="0.01" step="0.01" value={exit.exit_price} onChange={event => setExit({ ...exit, exit_price: event.target.value })} required /></label><label>Charges<input type="number" min="0" step="0.01" value={exit.charges} onChange={event => setExit({ ...exit, charges: event.target.value })} /></label><label>Slippage cost<input type="number" min="0" step="0.01" value={exit.slippage} onChange={event => setExit({ ...exit, slippage: event.target.value })} /></label><button className="button button-primary" type="submit">Save exit</button></form>}
  </section>;
}

export function PortfolioSettings({ settings, refresh }) {
  const [values, setValues] = useState(settings?.config ?? {});
  const [notice, setNotice] = useState('');
  const [database, setDatabase] = useState(null);
  useEffect(() => setValues(settings?.config ?? {}), [settings]);
  useEffect(() => { fetch('/api/database/status', { cache: 'no-store' }).then(response => { if (!response.ok) throw Error(`HTTP ${response.status}`); return response.json(); }).then(setDatabase).catch(() => setDatabase(null)); }, []);
  const fields = [['capital','Capital (₹)'],['max_portfolio_risk_pct','Maximum portfolio risk (%)'],
    ['max_positions','Maximum stocks'],['max_stock_allocation_pct','Maximum stock allocation (%)'],
    ['max_sector_exposure_pct','Maximum sector exposure (%)'],['max_sector_positions','Maximum stocks per sector'],
    ['max_correlation','Maximum pair correlation'],['minimum_score','Minimum bullish score'],
    ['maximum_atr_pct','Maximum ATR (%)'],['minimum_samples','Minimum historical samples'],
    ['charges_bps','Estimated charges (bps/side)'],['slippage_bps','Estimated slippage (bps/side)']];
  async function save(event) {
    event.preventDefault();
    try {
      const response = await fetch('/api/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(Object.fromEntries(Object.entries(values).map(([key, value]) => [key, Number(value)]))) });
      const payload = await response.json();
      if (!response.ok) throw Error(typeof payload.detail === 'string' ? payload.detail : 'Invalid settings');
      setNotice(`Saved as strategy version ${payload.strategy_version}. Applies to the next verified scan.`); refresh();
    } catch (failure) { setNotice(failure.message); }
  }
  return <section className="portfolio-section" id="settings"><div className="section-heading"><div><span className="eyebrow">VERSIONED RESEARCH CONFIGURATION</span><h2>Portfolio settings</h2><p>Saving creates a new strategy version for future snapshots. Existing scores, portfolios and scoring weights remain unchanged.</p></div></div>
    <div className="database-card"><div><span className="eyebrow">HISTORICAL DATABASE</span><h3>{database ? `${database.engine} · ${database.database}` : 'Checking database…'}</h3><p>Schema version {database?.schema_version ?? '—'} · Stocks {database?.counts?.stock_master ?? '—'} · Candles {database?.counts?.historical_ohlcv?.toLocaleString('en-IN') ?? '—'} · Scan runs {database?.counts?.scan_runs ?? '—'} · Weekly portfolios {database?.counts?.weekly_portfolios ?? '—'}</p></div><span className="database-state">{database ? 'Connected' : 'Unavailable'}</span></div>
    <form onSubmit={save}><div className="settings-grid">{fields.map(([key,label]) => <label key={key}>{label}<input type="number" step="any" value={values[key] ?? ''} onChange={event => setValues({ ...values, [key]: event.target.value })} required /></label>)}</div><button className="button button-primary" type="submit">Save next-scan settings</button></form>
    {notice && <p role="status" className="fine-print">{notice}</p>}<p className="fine-print">Fixed scanner weights: trend 20, RSI 15, volume 20, breakout 20, relative strength 15, MACD 10. Data source: free Yahoo Finance daily OHLCV. Scan schedule: weekdays 5 PM IST through the existing scheduler. Corporate events are unavailable from this provider.</p>
  </section>;
}
