import React, { useEffect, useMemo, useState } from 'react';

const money = value => value == null ? '—' : `₹${Number(value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const outcome = signal => ({
  TARGET_2R: '1:2 target reached', TARGET_1R_ONLY: '1:1 reached; 1:2 missed',
  STOP_AFTER_1R: '1:1 reached, then stop', STOP_FIRST: 'Stop before 1:1',
  NO_LEVEL_HIT: 'Neither target nor stop in 5 sessions',
  AMBIGUOUS_SAME_CANDLE: 'Order unclear in daily candle',
  LEVELS_UNAVAILABLE: 'Saved levels unavailable',
  DATA_GAP: 'Stock candles missing', STALE_DATA: 'Scan data stale',
  TARGET_1R_PENDING: '1:1 reached; review pending', PENDING: 'Review pending',
})[signal.status] ?? signal.status;

export function AccuracySummary({ report, basketBacktest, error }) {
  const research = report?.research;
  const backtest = basketBacktest?.metrics;
  return <section className="accuracy-summary" aria-labelledby="accuracy-summary-title">
    <div className="accuracy-summary-heading"><div><span className="eyebrow">HISTORICAL EVIDENCE</span><h2 id="accuracy-summary-title">How has this tool performed?</h2><p>Saved 95+ price-level observations and simulated trades are separate results.</p></div><a href="#accuracy" className="text-link">View every stock and outcome →</a></div>
    {error ? <p role="alert">Accuracy records unavailable: {error}</p> : !report ? <p role="status">Loading saved accuracy records…</p> : <>
      <div className="accuracy-summary-grid">
        <div><span>95+ research stocks</span><strong>{research.total}</strong><small>First signal per stock per week</small></div>
        <div><span>Completed reviews</span><strong>{research.resolved}</strong><small>{research.pending} still pending</small></div>
        <div><span>Reached 1:1</span><strong>{research.reached_1r}</strong><small>{research.reached_1r_pending} await final review</small></div>
        <div><span>Reached 1:2</span><strong>{research.reached_2r}</strong><small>Observed price level</small></div>
        <div><span>Stop before 1:1</span><strong>{research.stop_before_1r}</strong><small>Observed price level</small></div>
        <div><span>Approved Buy setups</span><strong>{report.approved.total}</strong><small>Separate from 95+ scores</small></div>
      </div>
      <div className="accuracy-summary-result"><div><b>95+ signal success rate</b><strong>{research.first_1r_rate_pct == null ? 'Insufficient data' : `${research.first_1r_rate_pct}%`}</strong><small>{research.resolved} completed reviews; {research.minimum_for_rate} required before displaying a rate</small></div><div><b>Executed basket backtest</b><strong>{backtest?.total_trades ? `${backtest.winning_trades}/${backtest.total_trades} wins · ${backtest.win_rate_pct}%` : 'Insufficient data'}</strong><small>{backtest?.total_trades ? `${backtest.net_return_pct}% net after estimated costs · validation ${basketBacktest?.validation?.net_return_pct ?? '—'}%` : 'No saved simulated trades'}</small></div></div>
      <p className="accuracy-summary-note">A 95+ score is technical alignment, not a 95% win probability. Target touches do not include broker fills, charges or realized profit.</p>
    </>}
  </section>;
}

export default function Accuracy({ basketBacktest }) {
  const [report, setReport] = useState(null);
  const [error, setError] = useState('');
  const [group, setGroup] = useState('research');
  const [week, setWeek] = useState('all');
  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/signal-accuracy', { cache: 'no-store', signal: controller.signal })
      .then(async response => { if (!response.ok) throw Error(`Accuracy data unavailable (HTTP ${response.status})`); return response.json(); })
      .then(setReport).catch(failure => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, []);
  const metrics = report?.[group];
  const weeks = useMemo(() => [...new Set((report?.signals ?? []).map(item => item.week_start))], [report]);
  const signals = (report?.signals ?? []).filter(item =>
    (group === 'research' || group === 'scanner_eligible' && item.eligible || group === 'approved' && item.approved_for_week) &&
    (week === 'all' || item.week_start === week));
  const past = basketBacktest?.metrics;
  return <section className="accuracy-page portfolio-section" id="signal-accuracy">
    <div className="section-heading"><div><span className="eyebrow">VERIFIED SIGNAL RECORD</span><h2>Signal accuracy</h2>
      <p>See what happened after each saved 95+ signal. Research signals, scanner eligible stocks and approved Buy setups are measured separately.</p></div></div>
    {error && <div className="notice error" role="alert">{error}</div>}
    {!report && !error && <p role="status">Loading saved signal outcomes…</p>}
    {report && <>
      <div className="accuracy-explain"><strong>What this measures</strong><p>One first 95+ signal per stock per selection week. Target and stop levels are checked for up to five completed sessions after the scan became available. A target touch is a price observation, not a completed trade or net profit.</p></div>
      <div className="accuracy-tabs" role="group" aria-label="Signal group">
        {[['research', 'All 95+ research signals'], ['scanner_eligible', 'Passed scanner filters'], ['approved', 'Approved Buy setups']].map(([key, label]) =>
          <button type="button" key={key} className={group === key ? 'active' : ''} aria-pressed={group === key} onClick={() => setGroup(key)}>{label} <b>{report[key].total}</b></button>)}
      </div>
      <div className="accuracy-metrics">
        <div><span>Signals saved</span><strong>{metrics.total}</strong></div>
        <div><span>Outcome resolved</span><strong>{metrics.resolved}</strong></div>
        <div><span>Reached 1:1 first</span><strong>{metrics.reached_1r}</strong><small>{metrics.reached_1r_pending} await final 5-day result</small></div>
        <div><span>Reached 1:2</span><strong>{metrics.reached_2r}</strong></div>
        <div><span>Stop before 1:1</span><strong>{metrics.stop_before_1r}</strong></div>
        <div><span>No level hit</span><strong>{metrics.no_level_hit}</strong></div>
        <div><span>Pending</span><strong>{metrics.pending}</strong></div>
        <div><span>Unclear / missing data</span><strong>{metrics.unclear_or_missing}</strong></div>
      </div>
      <div className="accuracy-rate"><b>Observed 1:1 first rate: {metrics.first_1r_rate_pct == null ? 'INSUFFICIENT HISTORICAL DATA' : `${metrics.first_1r_rate_pct}%`}</b><span>{metrics.resolved} resolved signals · at least {metrics.minimum_for_rate} required to display a rate. This is not a probability of future profit.</span></div>
      <div className={`accuracy-backtest ${past?.net_return_pct < 0 ? 'negative' : ''}`}><b>Separate executed backtest</b><p>{past?.total_trades ? `${past.total_trades} simulated trades · ${past.net_return_pct}% net return after estimated costs · validation segment ${basketBacktest?.validation?.net_return_pct ?? '—'}%` : 'No saved executed basket backtest available.'} Backtest trades and reference-level touches are different evidence.</p></div>
      <div className="accuracy-list-head"><h3>Stock-by-stock record</h3><label>Selection week <select value={week} onChange={event => setWeek(event.target.value)}><option value="all">All saved weeks</option>{weeks.map(item => <option key={item} value={item}>{item}</option>)}</select></label></div>
      <p className="fine-print">Showing {signals.length} stock-week signals. Repeated daily scores of the same stock in one week count once, from its first 95+ scan.</p>
      <div className="table-wrap accuracy-table"><table><thead><tr><th>Stock / score</th><th>Signal date</th><th>Scan available</th><th>Selection status</th><th>Entry reference</th><th>Stop</th><th>1:1 / 1:2</th><th>Observed outcome</th></tr></thead><tbody>
        {signals.length ? signals.map(item => <tr key={`${item.week_start}-${item.symbol}`}><td><b>{item.symbol}</b><small>{Number(item.score).toFixed(1)}/100</small></td><td>{item.signal_date}</td><td>{item.scan_timestamp?.slice(0, 16).replace('T', ' ')}</td><td>{item.approved_for_week ? 'Approved Buy setup' : item.eligible ? 'Scanner only' : 'Score only'}</td><td>{money(item.entry_reference)}</td><td>{money(item.stop)}</td><td>{money(item.target1)} / {money(item.target2)}</td><td><b>{outcome(item)}</b><small>{item.hit_1r_date ? `1:1 ${item.hit_1r_date}` : ''}{item.hit_2r_date ? ` · 1:2 ${item.hit_2r_date}` : ''}{item.hit_stop_date ? ` · Stop ${item.hit_stop_date}` : ''}{!item.hit_1r_date && !item.hit_2r_date && !item.hit_stop_date ? `${item.observed_sessions}/5 sessions observed` : ''}</small></td></tr>) : <tr><td colSpan="8">No saved signals in this selection.</td></tr>}
      </tbody></table></div>
      <p className="fine-print">{report.limitations} Same-candle stop and target cases stay unclear. A 1:1 hit followed by a stop is shown explicitly. No observed rate is shown from fewer than 30 resolved signals.</p>
    </>}
  </section>;
}
