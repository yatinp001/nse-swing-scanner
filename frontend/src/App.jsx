import React, { useEffect, useMemo, useState } from 'react';
import { planBasket } from './basketMath.js';
import { WeeklySetupReview, WeeklyPortfolioBuilder, WeeklyComparison, StrategyAnalytics, TradeHistory, PortfolioSettings } from './PortfolioSections.jsx';
import ActionCenter from './ActionCenter.jsx';
import Accuracy from './Accuracy.jsx';

const currency = value => value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value))
  ? `₹${Number(value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : '—';
const number = (value, digits = 1) => value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value))
  ? Number(value).toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits }) : '—';
const dateLabel = value => value
  ? new Date(`${value}T12:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—';

const PAGES = [
  ['overview', 'Trading dashboard', 'Trade setups and position alerts at a glance'],
  ['candidates', 'Bullish stocks', 'Shortlist, charts and scores'],
  ['portfolio', 'Portfolio builder', 'Allocation and risk plan'],
  ['weekly', 'Weekly comparison', 'Saved portfolio history'],
  ['accuracy', 'Signal accuracy', 'Saved 95+ outcomes and historical evidence'],
  ['market', 'Market analysis', 'Indices, breadth and sectors'],
  ['backtests', 'Backtesting', 'Historical simulations'],
  ['analytics', 'Strategy analytics', 'Evidence by score and regime'],
  ['trades', 'My holdings', 'Bought stocks and daily exit reviews'],
  ['research', 'Research log', 'Signals, scans and watchlist'],
  ['settings', 'Settings', 'Versioned portfolio rules'],
];

function Rule({ label, value, points, max }) {
  const width = Math.max(0, Math.min(100, Number(points) / max * 100));
  return <div className="rule">
    <div className="rule-top"><span title={`${label}: ${value}. Maximum ${max} points.`}>{label} ⓘ</span><strong>{number(points)} / {max}</strong></div>
    <div className="rule-val">{value}</div>
    <div className="bar"><i style={{ width: `${width}%` }} /></div>
  </div>;
}

function StockChart({ stock }) {
  const [candles, setCandles] = useState([]);
  const [error, setError] = useState('');
  const [range, setRange] = useState('3M');
  const [hover, setHover] = useState(null);
  useEffect(() => {
    if (!stock?.symbol) return;
    let active = true;
    setCandles([]); setError('');
    fetch(`/api/chart/${encodeURIComponent(stock.symbol)}`).then(async response => {
      const payload = await response.json();
      if (!response.ok) throw Error(payload.detail || 'Chart unavailable');
      if (active) setCandles(payload.candles);
    }).catch(failure => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [stock?.symbol]);
  const limits = { '1D': 1, '1W': 5, '1M': 21, '3M': 63, '6M': 126 };
  const bars = candles.slice(-limits[range]);
  const values = bars.flatMap(bar => [bar.High, bar.Low]).filter(Number.isFinite);
  if (Number.isFinite(stock.stop)) values.push(stock.stop);
  if (Number.isFinite(stock.target_2r)) values.push(stock.target_2r);
  const min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
  const y = value => 165 - (value - min) / span * 135;
  const x = index => 32 + index * (820 / Math.max(1, bars.length));
  const line = key => bars.map((bar, index) => Number.isFinite(bar[key]) ? `${x(index) + 3},${y(bar[key])}` : null).filter(Boolean).join(' ');
  const maxVolume = Math.max(1, ...bars.map(bar => bar.Volume || 0));
  const macdScale = Math.max(1, ...bars.flatMap(bar => [Math.abs(bar.macd || 0), Math.abs(bar.signal || 0)]));
  const macdY = value => 280 - value / macdScale * 17;
  return <section className="chart-section"><div className="chart-head"><h4>Historical candles & indicators</h4><div>{Object.keys(limits).map(value => <button className={range === value ? 'active' : ''} key={value} type="button" onClick={() => setRange(value)}>{value}</button>)}</div></div>
    {error ? <p className="input-error">{error}</p> : !candles.length ? <p className="fine-print">Loading actual historical candles…</p> : <>
      <div className="chart-scroll"><svg viewBox="0 0 900 310" role="img" aria-label={`${stock.symbol} candlestick chart with moving averages, volume, RSI and MACD`}>
        {[stock.close, stock.stop, stock.target_1r, stock.target_2r, stock.breakout_10d].filter(Number.isFinite).map((value, index) => <g key={`${value}-${index}`}><line x1="25" x2="875" y1={y(value)} y2={y(value)} stroke={['#244b69','#d55b5b','#0b9b85','#0b9b85','#bd8b3e'][index]} strokeDasharray="4 4" opacity=".55" /><text x="840" y={y(value) - 3} fontSize="9">{number(value, 0)}</text></g>)}
        {bars.map((bar, index) => { const center = x(index) + 3; const rising = bar.Close >= bar.Open; const prior = candles.findIndex(item => item.date === bar.date); const priorHigh = Math.max(...candles.slice(Math.max(0, prior - 10), prior).map(item => item.High)); const breakout = prior >= 10 && bar.Close > priorHigh; return <g key={bar.date} onMouseEnter={() => setHover(bar)}><line x1={center} x2={center} y1={y(bar.High)} y2={y(bar.Low)} stroke={rising ? '#0f9e88' : '#c75858'} /><rect x={center - 2} y={Math.min(y(bar.Open), y(bar.Close))} width="5" height={Math.max(1, Math.abs(y(bar.Open) - y(bar.Close)))} fill={rising ? '#0f9e88' : '#c75858'} />{breakout && <circle cx={center} cy={y(bar.High) - 5} r="2.5" fill="#e6a135" />}<rect x={center - 2} y={215 - (bar.Volume || 0) / maxVolume * 35} width="5" height={(bar.Volume || 0) / maxVolume * 35} fill={rising ? '#8bd5c9' : '#e5a5a5'} /></g>; })}
        {['ema20','ema50','ema200'].map((key, index) => <polyline key={key} points={line(key)} fill="none" stroke={['#167ab7','#e3a239','#7654aa'][index]} strokeWidth="1.5" />)}
        <text x="25" y="238" fontSize="11">RSI 14</text><line x1="32" x2="875" y1={245} y2={245} stroke="#ddd" strokeDasharray="3 3" /><polyline points={bars.map((bar, index) => Number.isFinite(bar.rsi) ? `${x(index) + 3},${257 - (bar.rsi - 50) * .22}` : null).filter(Boolean).join(' ')} fill="none" stroke="#ab62ad" strokeWidth="1.5" />
        <text x="25" y="305" fontSize="11">MACD · line / signal / histogram</text><line x1="32" x2="875" y1="280" y2="280" stroke="#bac9cd" />{bars.map((bar,index) => <line key={bar.date} x1={x(index) + 3} x2={x(index) + 3} y1="280" y2={macdY((bar.macd || 0) - (bar.signal || 0))} stroke={(bar.macd || 0) >= (bar.signal || 0) ? '#9cd8c5' : '#e5aaaa'} strokeWidth="4" />)}<polyline points={bars.map((bar,index) => `${x(index) + 3},${macdY(bar.macd || 0)}`).join(' ')} fill="none" stroke="#0f8b86" strokeWidth="1.5" /><polyline points={bars.map((bar,index) => `${x(index) + 3},${macdY(bar.signal || 0)}`).join(' ')} fill="none" stroke="#d19b3d" strokeWidth="1.5" />
      </svg></div><p className="fine-print">{hover ? `${hover.date} · O ${currency(hover.Open)} H ${currency(hover.High)} L ${currency(hover.Low)} C ${currency(hover.Close)} · Volume ${number(hover.Volume, 0)} · RSI ${number(hover.rsi)}` : 'Hover a candle for OHLCV. Blue EMA20 · amber EMA50 · purple EMA200. Dashed lines show reference levels.'}</p>
    </>}
  </section>;
}

function FeeReference({ entry, exitPrice, quantity }) {
  const [estimate, setEstimate] = useState(null);
  useEffect(() => {
    if (!(entry > 0 && exitPrice > 0 && quantity > 0)) { setEstimate(null); return; }
    let active = true;
    const params = new URLSearchParams({ entry, exit_price: exitPrice, quantity });
    fetch(`/api/fee-reference?${params}`).then(response => response.json())
      .then(payload => { if (active) setEstimate(payload); })
      .catch(() => { if (active) setEstimate(null); });
    return () => { active = false; };
  }, [entry, exitPrice, quantity]);
  if (!estimate?.total_estimated_fees) return null;
  return <div className="fee-reference"><h4>NSE delivery fee reference</h4>
    <p className="fine-print">Separate Zerodha example for the selected target and quantity. The planner above still uses generic 15 bps/side; these figures are not mixed into its risk/reward. Slippage and broker-specific rounding are excluded.</p>
    <div className="calculator-results">{[['Brokerage', estimate.brokerage], ['STT', estimate.stt],
      ['Exchange charges', estimate.exchange_transaction], ['SEBI + IPFT', estimate.sebi + estimate.ipft],
      ['GST', estimate.gst], ['Stamp duty', estimate.stamp_duty], ['DP charge on sell', estimate.dp_on_sell],
      ['Total reference fees', estimate.total_estimated_fees], ['Net P&L before slippage', estimate.net_pnl_before_slippage]]
      .map(([label, value]) => <div key={label}><span>{label}</span><strong>{currency(value)}</strong></div>)}</div>
    <p className="fine-print">Published fee schedule checked {estimate.as_of}: <a href={estimate.source} target="_blank" rel="noreferrer">Zerodha charges</a>. No broker account is connected.</p>
  </div>;
}

function StockDetail({ stock, historical }) {
  const [capital, setCapital] = useState('30000');
  const [entryInput, setEntryInput] = useState('');
  const [stopInput, setStopInput] = useState('');
  const [targetInput, setTargetInput] = useState('');
  const [riskInput, setRiskInput] = useState('1');
  const [allocationInput, setAllocationInput] = useState('100');
  const [historyStats, setHistoryStats] = useState(null);
  useEffect(() => {
    setEntryInput(stock ? String(stock.close) : '');
    setStopInput(stock ? String(stock.stop) : '');
    setTargetInput(stock ? String(stock.target_2r) : '');
  }, [stock?.symbol]);
  useEffect(() => {
    if (!stock?.symbol || !stock?.date) return;
    let active = true;
    setHistoryStats(null);
    fetch(`/api/stock-history/${encodeURIComponent(stock.symbol)}?as_of=${stock.date}`)
      .then(response => response.json()).then(payload => { if (active) setHistoryStats(payload); })
      .catch(() => { if (active) setHistoryStats({ status: 'INSUFFICIENT HISTORICAL DATA' }); });
    return () => { active = false; };
  }, [stock?.symbol, stock?.date]);
  if (!stock) return <article className="detail-card"><div className="empty">Select a stock to see its complete setup.</div></article>;

  const checks = [
    ['Above 20 & 50 EMA', stock.close > stock.ema20 && stock.close > stock.ema50],
    ['RSI 55–68', stock.rsi14 >= 55 && stock.rsi14 <= 68],
    ['Volume ≥1.5×', stock.volume_x >= 1.5],
    ['10-day breakout', stock.close > stock.breakout_10d],
    ['Beats Nifty', stock.relative_10d_pct > 0],
    ['MACD confirmed', stock.macd_ok],
    ['2R room check', stock.risk_ok],
    ['Liquidity ≥₹1 crore / day', stock.liquidity_ok !== false],
  ];
  const entry = Number(entryInput), stop = Number(stopInput), risk = entry - stop;
  const cash = Number(capital), target = Number(targetInput), riskPct = Number(riskInput), allocation = Number(allocationInput);
  const validPlan = [entry, stop, target, cash, riskPct, allocation].every(Number.isFinite) &&
    entryInput !== '' && stopInput !== '' && targetInput !== '' && capital !== '' &&
    entry > stop && stop >= 0 && target > entry && cash > 0 && riskPct > 0 && riskPct <= 5 && allocation > 0 && allocation <= 100;
  const target1 = validPlan ? entry + risk : null;
  const target2 = validPlan ? target : null;
  const chargeRate = .0015, slipRate = .001;
  const estimatedEntry = entry * (1 + slipRate);
  const estimatedStop = stop * (1 - slipRate);
  const costAdjustedRisk = estimatedEntry - estimatedStop + (estimatedEntry + estimatedStop) * chargeRate;
  const quantity = validPlan
    ? Math.max(0, Math.min(Math.floor(cash * riskPct / 100 / costAdjustedRisk),
      Math.floor(cash * allocation / 100 / (estimatedEntry * (1 + chargeRate))))) : null;
  const investment = quantity === null ? null : quantity * estimatedEntry;
  const plannedLoss = quantity === null ? null : quantity * costAdjustedRisk;
  const estimatedTargetExit = target2 === null ? null : target2 * (1 - slipRate);
  const potentialProfit = quantity === null ? null : quantity * (estimatedTargetExit - estimatedEntry - (estimatedEntry + estimatedTargetExit) * chargeRate);
  const netRR = plannedLoss > 0 ? potentialProfit / plannedLoss : null;

  return <article className="detail-card" aria-live="polite">
    <div className="detail-head">
      <div><span className="eyebrow">{historical ? 'HISTORICAL SETUP · NO CURRENT TRADE' : 'TECHNICAL CANDIDATE · CHECK BUY STATUS ON DASHBOARD'}</span><h3>{stock.symbol}</h3>
        <p>{stock.company ? `${stock.company} · ` : ''}{stock.score >= 95 ? '95+ technical score' : stock.score >= 90 ? '90+ technical score' : '80+ technical score'} · Data {dateLabel(stock.date)} · Cash delivery · 3–5 trading days</p></div>
      <div className="detail-score">{number(stock.score)} <small>/ 100</small></div>
    </div>
    <p className="fine-print">Reference entry zone {currency(stock.entry_zone_low)}–{currency(stock.entry_zone_high)} · Current reference close {currency(stock.close)}. A candidate passes only when all six bullish checks, the risk check, and the 80-point threshold pass.</p>
    <div className="rule-list">
      <Rule label="Trend" value={`20 EMA ${currency(stock.ema20)} · 50 EMA ${currency(stock.ema50)}`} points={stock.trend_points} max={20} />
      <Rule label="RSI momentum" value={`RSI(14) ${number(stock.rsi14)}`} points={stock.rsi_points} max={15} />
      <Rule label="Volume" value={`${number(stock.volume_x, 2)}× prior 20-day average`} points={stock.volume_points} max={20} />
      <Rule label="Resistance breakout" value={`Prior 10-day high ${currency(stock.breakout_10d)}`} points={stock.breakout_points} max={20} />
      <Rule label="Relative strength" value={`${number(stock.relative_10d_pct, 2)} percentage points vs Nifty`} points={stock.relative_points} max={15} />
      <Rule label="MACD" value={`${number(stock.macd, 3)} vs signal ${number(stock.macd_signal, 3)}`} points={stock.macd_points} max={10} />
    </div>
    <ul className="check-list">{checks.map(([label, pass]) =>
      <li key={label} className={pass ? 'pass' : ''}>{pass ? '✓' : '✕'} {label}</li>)}</ul>
    <div className="analysis-notes"><div><b>Bullish evidence</b><p>{checks.filter(([, pass]) => pass).map(([label]) => label).join(' · ') || 'No confirmed bullish checks'}</p></div><div><b>Warnings</b><p>{checks.filter(([, pass]) => !pass).map(([label]) => label).join(' · ') || 'No rule failure. Gap and event risks still need review.'}</p></div></div>
    <p className="fine-print">OHLC {currency(stock.open)} / {currency(stock.high)} / {currency(stock.low)} / {currency(stock.close)} · Volume {number(stock.volume, 0)} · Average traded value {currency(stock.avg_traded_value_20d)} · EMA200 {currency(stock.ema200)} · Prior 5/20-day highs {currency(stock.breakout_5d)} / {currency(stock.breakout_20d)} · Relative 5/20-day {number(stock.relative_5d_pct, 2)} / {number(stock.relative_20d_pct, 2)} pp</p>
    <div className="analysis-notes"><div><b>Trailing 3–5 session history</b><p>{historyStats?.status === 'sufficient' ? `${historyStats.sample_size} non-overlapping samples · Positive 3D ${number(historyStats.positive_3d_pct, 2)}% · Positive 5D ${number(historyStats.positive_5d_pct, 2)}% · Average 5D ${number(historyStats.average_5d_pct, 2)}% · ATR14 ${currency(historyStats.atr14)}` : historyStats?.status ?? 'Loading historical sample…'}</p></div><div><b>Range and uncertainty</b><p>{historyStats?.status === 'sufficient' ? `5D positive-frequency interval ${number(historyStats.positive_5d_ci95?.[0], 2)}–${number(historyStats.positive_5d_ci95?.[1], 2)}% · Average favourable ${number(historyStats.average_mfe_pct, 2)}% · adverse ${number(historyStats.average_mae_pct, 2)}%. Unconditional trailing history, not this score's win probability.` : 'A verified scan must first store enough completed candles.'}</p></div></div>
    <StockChart stock={stock} />
    <div className="trade-plan" id="trade-planner">
      <h4>Trade calculator</h4>
      <p className="fine-print">Set cash, entry, stop, target, risk and capital allocation for one stock. The reference close is an end-of-day price; check the next session open. For multiple stocks, use the weekly portfolio builder's shared 1% total risk budget.</p>
      <div className="calculator-inputs">
        <label>Available cash (₹)<input type="number" min="0" step="1000" inputMode="decimal" placeholder="10,000–50,000"
          value={capital} onChange={event => setCapital(event.target.value)} /></label>
        <label>Entry price (₹)<input type="number" min="0" step="0.01" inputMode="decimal" value={entryInput} onChange={event => setEntryInput(event.target.value)} /></label>
        <label>Stop-loss (₹)<input type="number" min="0" step="0.01" inputMode="decimal" value={stopInput} onChange={event => setStopInput(event.target.value)} /></label>
        <label>Target price (₹)<input type="number" min="0" step="0.01" inputMode="decimal" value={targetInput} onChange={event => setTargetInput(event.target.value)} /></label>
        <label>Risk per trade (%)<input type="number" min="0.1" max="5" step="0.1" inputMode="decimal" value={riskInput} onChange={event => setRiskInput(event.target.value)} /></label>
        <label>Max capital allocation (%)<input type="number" min="1" max="100" step="1" inputMode="decimal" value={allocationInput} onChange={event => setAllocationInput(event.target.value)} /></label>
      </div>
      {!validPlan && <p className="input-error">Enter valid cash, entry above stop, target above entry, risk 0–5%, and allocation 1–100%.</p>}
      <div className="plan-grid">
        <div><span>Reference close</span><strong>{currency(stock.close)}</strong></div>
        <div><span>Target 1 · 1R</span><strong>{currency(target1)}</strong></div>
        <div><span>Selected target</span><strong>{currency(target2)}</strong></div>
        <div><span>Gross risk / share</span><strong>{validPlan ? currency(risk) : '—'}</strong></div>
      </div>
      <div className="calculator-results">
        <div><span>Number of shares</span><strong>{quantity ?? '—'}</strong></div>
        <div><span>Investment amount</span><strong>{currency(investment)}</strong></div>
        <div><span>Max planned loss at stop</span><strong>{currency(plannedLoss)}</strong></div>
        <div><span>Potential profit at target</span><strong>{currency(potentialProfit)}</strong></div>
        <div><span>Gross risk / reward</span><strong>{validPlan ? `1 : ${number((target - entry) / risk, 2)}` : '—'}</strong></div>
        <div><span>Estimated net risk / reward</span><strong>{netRR === null ? '—' : `1 : ${number(netRR, 2)}`}</strong></div>
      </div>
      {quantity === 0 && <p className="input-error">At this price, one share exceeds the allocation or risk budget.</p>}
      {validPlan && (target - entry) / risk < 2 && <p className="input-error">Selected target is below the desired 1:2 gross risk/reward.</p>}
      <p className="fine-print">Planned loss and profit include illustrative charges of 15 bps per side and slippage of 10 bps per side. A gap through the stop can cause a larger loss. Target 2 is a gross 2R level; estimated net ratio may be lower.</p>
      {validPlan && quantity > 0 && <FeeReference entry={entry} exitPrice={target} quantity={quantity} />}
    </div>
  </article>;
}

const rules = [
  ['Trend · 20 pts', 'Close above both 20 EMA and 50 EMA. Each average contributes 10 points.'],
  ['Momentum · 15 pts', 'RSI(14) must be 55–68. Above 70 is rejected for a fresh entry.'],
  ['Volume · 20 pts', 'Today’s volume must be at least 1.5× the previous 20-session average.'],
  ['Breakout · 20 pts', 'Close must exceed the previous 10-session high, excluding today.'],
  ['Relative strength · 15 pts', 'Stock’s matching 10-session return must beat the Nifty 50 return.'],
  ['MACD · 10 pts', 'A bullish crossover or a positive, rising MACD histogram confirms momentum.'],
];

function BasketPlanner({ top10, historical, backtest }) {
  const [capital, setCapital] = useState('30000');
  const [allocation, setAllocation] = useState('20');
  const [risk, setRisk] = useState('1');
  const [maxPositions, setMaxPositions] = useState('5');
  const cash = Number(capital);
  const { valid, slots, candidates, positions, executableCount, invested, totalRisk, allWin, worstThreeWin } =
    planBasket(top10, { capital, allocationPct: allocation,
      riskPct: Number(risk) / Math.max(1, Number(maxPositions)), maxPositions });
  return <section className="basket-section" id="basket-planner"><div className="section-heading"><div><span className="eyebrow">95+ SCORE RESEARCH</span><h2>Score-only basket scenario</h2><p>A separate hypothetical sizing model for up to five 95+ setups. These are not the optimizer's selected trades; score is technical alignment, not profit probability.</p></div></div>
    {backtest?.metrics?.total_trades > 0 && <div className={`performance-banner ${backtest.metrics.net_return_pct < 0 ? 'negative' : 'positive'}`}>Historical 95+ basket ({backtest.assumptions?.allocation_pct_per_stock}% allocation per stock): {backtest.metrics.total_trades} trades · {number(backtest.metrics.win_rate_pct, 2)}% winners · {number(backtest.metrics.net_return_pct, 2)}% net return. A 95 score did not mean a 95% win rate.</div>}
    {backtest?.metrics?.net_return_pct < 0 && <div className="notice error" role="alert">RESEARCH ONLY — this 95+ basket lost money in the saved historical test. The table below is a planning model, not a validated buy recommendation.</div>}
    {historical && <div className="notice error">Saved shortlist is historical or unverified. This basket is an illustration, not a current buy list.</div>}
    <div className="basket-controls"><label>Capital (₹)<input type="number" min="1000" value={capital} onChange={event => setCapital(event.target.value)} /></label><label>Max positions<input type="number" min="1" max="5" value={maxPositions} onChange={event => setMaxPositions(event.target.value)} /></label><label>Allocation per stock (%)<input type="number" min="1" max="100" value={allocation} onChange={event => setAllocation(event.target.value)} /></label><label>Total basket risk limit (%)<input type="number" min="0.1" max="5" step="0.1" value={risk} onChange={event => setRisk(event.target.value)} /></label></div>
    {!valid && <p className="input-error">Enter valid capital and positions; positions × allocation must be at most 100%, with risk up to 5% per stock.</p>}
    <div className="basket-summary"><div><span>Executable / qualified</span><strong>{executableCount} / {candidates.length}</strong></div><div><span>Estimated cash committed</span><strong>{currency(invested)}</strong></div><div><span>Combined planned stop loss</span><strong>{currency(totalRisk)}</strong><small>{cash > 0 ? `${number(totalRisk / cash * 100, 2)}% of capital` : ''}</small></div><div><span>All selected reach target</span><strong>{executableCount ? currency(allWin) : '—'}</strong></div><div><span>3 targets + 2 stops</span><strong>{worstThreeWin == null ? '—' : currency(worstThreeWin)}</strong></div></div>
    <p className="fine-print">3 winners / 2 losers is the least favourable assignment among five executable positions, after estimated 15 bps charges and 10 bps slippage per side. It is a scenario, not a forecast. Combined planned loss is a share of capital, not the probability of losing. A gap through a stop can lose more. {executableCount < 5 ? `Only ${executableCount} executable position${executableCount === 1 ? '' : 's'} available; no five-stock outcome is assumed.` : ''}</p>
    <div className="table-wrap"><table><thead><tr><th>Stock</th><th>Score</th><th>Reference entry</th><th>Stop</th><th>2R target</th><th>Net breakeven sell price</th><th>Shares</th><th>Investment incl. entry costs</th><th>Loss at stop</th><th>Profit at target</th><th>Net risk/reward</th></tr></thead><tbody>{positions.length ? positions.map(row => <tr key={row.symbol}><td>{row.symbol}</td><td>{number(row.score)}</td><td>{currency(row.close)}</td><td>{currency(row.stop)}</td><td>{currency(row.target_2r)}</td><td>{currency(row.breakeven)}</td><td>{row.quantity}</td><td>{currency(row.investment)}</td><td>{currency(row.plannedLoss)}</td><td>{currency(row.potentialProfit)}</td><td>{number(row.netRiskReward, 2)}× {row.netRiskReward < 2 ? '· below desired 2×' : ''}</td></tr>) : <tr><td colSpan="11">No executable 95+ basket position on the saved shortlist.</td></tr>}</tbody></table></div>
  </section>;
}

function MarketAnalysis({ market }) {
  const indices = market?.indices ?? {};
  const breadth = market?.breadth;
  const sectorLists = [
    ['Strongest 5 sectors', market?.strongest_5 ?? [], 'strong'],
    ['Weakest 5 sectors', market?.weakest_5 ?? [], 'weak'],
  ];
  return <section className="market-section" id="market-analysis" aria-labelledby="market-title">
    <div className="section-heading"><div><span className="eyebrow">MARKET DIRECTION</span><h2 id="market-title">Market analysis</h2>
      <p>{market?.date ? `As of ${dateLabel(market.date)} · end-of-day data` : 'Run a fresh scan to calculate market breadth and sector strength.'}</p></div></div>
    <div className="index-grid">{['Nifty 50', 'Bank Nifty', 'Nifty Midcap 50'].map(name => {
      const index = indices[name];
      return <article className="index-card" key={name}><span>{name}</span>
        {index ? <><strong>{number(index.close, 2)}</strong><div className="index-bottom"><span className={`trend ${index.trend.toLowerCase()}`}>{index.trend}</span><span>1D {number(index.day_pct, 2)}% · 5D {number(index.five_day_pct, 2)}%</span></div>
          <small>20 EMA {number(index.ema20, 2)}</small></>
          : <><strong>Unavailable</strong><small>{market?.index_errors?.[name] ?? 'No matching completed candle from the provider for this date.'}</small></>}
      </article>;
    })}</div>
    <div className="market-lower"><article className="breadth-card"><h3>Advance / decline</h3>
      {breadth ? <>{(breadth.status === 'insufficient_data' || (breadth.coverage_pct ?? breadth.coverage / 500 * 100) < 90) && <p className="input-error">INSUFFICIENT DATA — breadth is a partial sample.</p>}<div className="breadth-counts"><div><span>Advances</span><strong>{breadth.advances}</strong></div><div><span>Declines</span><strong>{breadth.declines}</strong></div><div><span>Unchanged</span><strong>{breadth.unchanged}</strong></div></div>
        <div className="breadth-bar"><i style={{ width: `${breadth.coverage ? breadth.advances / breadth.coverage * 100 : 0}%` }} /></div>
        <p>Partial sample A/D ratio <b>{breadth.ratio ?? '—'}</b> · {breadth.coverage} of {breadth.considered ?? 500} considered · Missing {breadth.missing ?? (500 - breadth.coverage)} · Coverage {number(breadth.coverage_pct ?? breadth.coverage / 500 * 100, 2)}% · Advances {number(breadth.advance_pct ?? breadth.advances / breadth.coverage * 100, 2)}%</p></>
        : <p>No market breadth has been calculated yet.</p>}
    </article><div className="sector-pair">{sectorLists.map(([title, sectors, tone]) => <article className="sector-card" key={title}><h3>{title}</h3>
      {sectors.length ? <ol>{sectors.map(sector => <li key={sector.sector}><span>{sector.sector}<small>{sector.stocks} stocks · vs Nifty {number(sector.vs_nifty_pct, 2)} pp</small></span><strong className={tone}>{number(sector.five_day_pct, 2)}%</strong></li>)}</ol>
        : <p>Sector data unavailable.</p>}</article>)}</div></div>
    {market?.sectors?.length > 0 && <details className="all-sectors"><summary>View all {market.sectors.length} sector groups</summary>
      <div className="all-sectors-grid">{market.sectors.map(sector => <div key={sector.sector}><span>{sector.sector}<small>{sector.stocks} stocks</small></span>
        <strong className={sector.five_day_pct >= 0 ? 'up' : 'down'}>{number(sector.five_day_pct, 2)}%</strong></div>)}</div></details>}
    <p className="method-note">{market?.sector_method ?? 'Sector strength will use current Nifty 500 members grouped by NSE Industry.'}</p>
  </section>;
}

const metricLabels = [
  ['total_trades', 'Total trades', ''], ['winning_trades', 'Winning trades', ''],
  ['losing_trades', 'Losing trades', ''], ['loss_rate_pct', 'Loss rate', '%'],
  ['near_breakeven_trades', 'Near break-even (±0.25%)', ''],
  ['win_rate_pct', 'Win rate', '%'], ['average_profit_pct', 'Average profit', '%'],
  ['average_loss_pct', 'Average loss', '%'], ['profit_factor', 'Profit factor', '×'],
  ['max_drawdown_pct', 'Maximum drawdown', '%'], ['average_holding_sessions', 'Average holding', ' sessions'],
  ['net_return_pct', 'Net return', '%'],
  ['gross_return_pct', 'Gross return', '%'],
  ['exposure_sessions', 'Exposure', ' sessions'],
];

function Backtesting({ initialSummary, initialBasketSummary, initialOptimizedSummary, comparisonSummaries = {} }) {
  const [mode, setMode] = useState('single');
  const [summary, setSummary] = useState(initialSummary);
  const [status, setStatus] = useState('idle');
  const [error, setError] = useState(null);
  const [capital, setCapital] = useState('30000');
  const [weeks, setWeeks] = useState('52');
  const [charges, setCharges] = useState('15');
  const [slippage, setSlippage] = useState('10');
  const [allocation, setAllocation] = useState('20');
  const [maxPositions, setMaxPositions] = useState('5');
  useEffect(() => { setSummary(mode === 'optimized' ? initialOptimizedSummary : mode === 'basket' ? initialBasketSummary : mode === 'single' ? initialSummary : comparisonSummaries[mode]); }, [mode, initialSummary, initialBasketSummary, initialOptimizedSummary, comparisonSummaries]);
  useEffect(() => {
    fetch(`/api/backtest?mode=${mode}`).then(r => r.json()).then(payload => {
      setStatus(payload.status); setError(payload.error);
      if (payload.result) setSummary(payload.result);
    }).catch(() => {});
  }, [mode]);
  useEffect(() => {
    if (status !== 'running') return;
    const timer = setInterval(() => fetch(`/api/backtest?mode=${mode}`).then(r => r.json()).then(payload => {
      setStatus(payload.status); setError(payload.error);
      if (payload.result && payload.status === 'complete') setSummary(payload.result);
    }).catch(error => setError(error.message)), 4000);
    return () => clearInterval(timer);
  }, [status, mode]);
  async function start() {
    setError(null);
    try {
      const response = await fetch('/api/backtest', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ capital: Number(capital), weeks: Number(weeks), charges_bps: Number(charges), slippage_bps: Number(slippage),
          mode, allocation_pct: Number(allocation), max_positions: Number(maxPositions), minimum_score: 95 }) });
      const payload = await response.json();
      if (!response.ok) throw Error(payload.detail?.[0]?.msg ?? payload.detail ?? `HTTP ${response.status}`);
      setStatus('running');
    } catch (failure) { setError(failure.message); }
  }
  const metrics = summary?.metrics;
  const assumptions = summary?.assumptions;
  const comparisonRows = [['Score only', initialBasketSummary], ['Equal capital', comparisonSummaries.equal_capital],
    ['Volatility weighted', comparisonSummaries.risk_weighted],
    ['Diversified', comparisonSummaries.diversified], ['Bullish regime only', comparisonSummaries.regime_filtered],
    ['Constrained optimizer', initialOptimizedSummary]];
  const inputSignature = item => item ? JSON.stringify([item.range?.first_signal, item.range?.last_signal,
    item.assumptions?.initial_capital, item.assumptions?.charges_bps_per_side,
    item.assumptions?.slippage_bps_per_side, item.assumptions?.max_positions,
    item.assumptions?.minimum_score, item.assumptions?.max_portfolio_risk_pct]) : null;
  const baselineSignature = inputSignature(initialBasketSummary);
  return <section className="backtest-section" id="backtesting" aria-labelledby="backtest-title">
    <div className="section-heading"><div><span className="eyebrow">HISTORICAL VALIDATION</span><h2 id="backtest-title">Backtesting & performance</h2>
      <p>{mode === 'optimized' ? 'Constrained 95+ portfolio with sector, correlation and total-risk limits.' : mode === 'single' ? 'One highest-ranked eligible cash trade per week.' : '95+ weekly basket variant with the same capital, total-risk and cost settings.'}</p></div>
      {metrics?.total_trades > 0 && <a className="text-link" href={`/api/download/${mode === 'single' ? 'trades' : `${mode}-trades`}`}>Download trades CSV</a>}</div>
    <div className="backtest-layout"><div className="backtest-settings"><h3>Run a backtest</h3>
      <div className="backtest-fields"><label>Strategy<select value={mode} disabled={status === 'running'} onChange={e => setMode(e.target.value)}><option value="single">Top 1 · score ≥80</option><option value="basket">Top score basket · 95+</option><option value="equal_capital">Equal capital basket · 95+</option><option value="risk_weighted">Volatility weighted · 95+</option><option value="diversified">Diversified basket · 95+</option><option value="regime_filtered">Bullish regime only · 95+</option><option value="optimized">Constrained weekly portfolio · 95+</option></select></label><label>Starting capital (₹)<input type="number" min="1000" step="1000" value={capital} onChange={e => setCapital(e.target.value)} /></label>
        <label>Weeks<input type="number" min="1" max="104" value={weeks} onChange={e => setWeeks(e.target.value)} /></label>
        {mode !== 'single' && <><label>Maximum positions<input type="number" min="1" max="10" value={maxPositions} onChange={e => setMaxPositions(e.target.value)} /></label><label>Capital allocation per stock (%)<input type="number" min="1" max="100" value={allocation} onChange={e => setAllocation(e.target.value)} /></label></>}
        <label>Charges / side (bps)<input type="number" min="0" max="100" value={charges} onChange={e => setCharges(e.target.value)} /></label>
        <label>Slippage / side (bps)<input type="number" min="0" max="100" value={slippage} onChange={e => setSlippage(e.target.value)} /></label></div>
      <button className="button button-primary" type="button" onClick={start} disabled={status === 'running'}>{status === 'running' ? 'Backtest running…' : 'Run backtest'}</button>
      {status === 'running' && <p className="run-status" role="status">Downloading historical data and evaluating weekly signals. This can take several minutes.</p>}
      {error && <p className="input-error" role="alert">{error}</p>}
      <p className="fine-print">Charges and slippage are estimates per side. Results use current Nifty 500 membership for past dates, so survivorship bias remains. No historical result guarantees a future outcome.</p>
    </div><div className="backtest-results">
      {metrics ? <>{!summary.strategy_version && <div className="notice error">Saved backtest predates the new data coverage and liquidity checks. Re-run after market close before comparing with current signals.</div>}<div className={`performance-banner ${metrics.net_return_pct < 0 ? 'negative' : 'positive'}`}>
        {metrics.total_trades === 0 ? 'No qualifying trades in this backtest window.'
          : metrics.net_return_pct < 0 ? 'Historical net result is negative. Treat this strategy as experimental and review trades before using it.'
            : 'Historical net result is positive, but it does not establish future performance.'}</div>
        {mode === 'optimized' && summary.research_diagnostics && <div className="notice">{summary.research_diagnostics.weeks_with_score_qualified_candidates} weeks had 95+ candidates. Rejection reasons: {Object.entries(summary.research_diagnostics.reasons).map(([reason, count]) => `${reason} (${count})`).join(' · ')}. Zero trades means this configuration has no validated return estimate.</div>}
        <div className="backtest-metrics">{metricLabels.map(([key, label, suffix]) => <div key={key}><span>{label}</span><strong>{metrics[key] == null ? '—' : `${number(metrics[key], key.includes('trades') ? 0 : 2)}${suffix}`}</strong></div>)}</div>
        {mode !== 'single' && <p className="method-note">Basket weeks {metrics.basket_weeks ?? 0} · Five-position weeks {metrics.five_position_weeks ?? '—'} · Winning weeks {metrics.winning_basket_weeks ?? 0} · Losing weeks {metrics.losing_basket_weeks ?? 0} · Average positions {number(metrics.average_positions_per_basket, 2)}. Stock allocation cap {assumptions?.allocation_pct_per_stock ?? allocation}%; planned total portfolio risk {assumptions?.max_portfolio_risk_pct ?? 'unavailable'}% (older saved runs may have used 1% per trade). Near break-even means net position return within ±0.25%, after estimated costs.</p>}
        <p className="method-note">{summary.range?.first_signal} to {summary.range?.last_signal} · {assumptions?.weeks_evaluated} weeks evaluated · {assumptions?.universe_size} current constituents · Total estimated charges {currency(metrics.total_charges)}. Nifty benchmark {summary.benchmark_return_pct == null ? 'not available in this saved run' : `${number(summary.benchmark_return_pct, 2)}%`}. Validation half {summary.validation?.net_return_pct == null ? 'not available in this saved run' : `${number(summary.validation.net_return_pct, 2)}% net across ${summary.validation.trades} trades`}. Drawdown uses closed trades.</p></>
        : <div className="empty">No backtest saved yet. Enter assumptions and run it to see net performance metrics.</div>}
    </div></div>
    <div className="table-wrap"><h3>Weekly strategy comparison</h3><p className="fine-print">Input match checks dates, capital, charges, slippage, slots, score and risk against the score-only run. The constrained optimizer uses a net 2R target while the other baskets use gross 2R; exit rules are therefore not fully identical.</p><table><thead><tr><th>Variant</th><th>Input match</th><th>Trades</th><th>Active weeks</th><th>Net return</th><th>Profit factor</th><th>Drawdown</th><th>Validation half</th></tr></thead><tbody>{comparisonRows.map(([label, item]) => <tr key={label}><td>{label}</td><td>{item ? inputSignature(item) === baselineSignature ? 'Yes' : 'No' : 'Pending'}</td><td>{item?.metrics?.total_trades ?? 'Pending'}</td><td>{item?.metrics?.basket_weeks ?? '—'}</td><td>{item?.metrics?.total_trades ? `${number(item.metrics.net_return_pct, 2)}%` : '—'}</td><td>{item?.metrics?.profit_factor == null ? '—' : number(item.metrics.profit_factor, 2)}</td><td>{item?.metrics?.max_drawdown_pct == null ? '—' : `${number(item.metrics.max_drawdown_pct, 2)}%`}</td><td>{item?.validation?.net_return_pct == null ? '—' : `${number(item.validation.net_return_pct, 2)}%`}</td></tr>)}</tbody></table></div>
  </section>;
}

function Scorecard({ scores }) {
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [threshold, setThreshold] = useState('0');
  const [sort, setSort] = useState('score');
  const [page, setPage] = useState(1);
  const filtered = useMemo(() => scores.filter(row =>
    (status === 'all' || row.status === status) && row.symbol.toUpperCase().includes(search.trim().toUpperCase()) && Number(row.score) >= Number(threshold)
  ).sort((a,b) => sort === 'symbol' ? a.symbol.localeCompare(b.symbol) : sort === 'price' ? Number(b.close) - Number(a.close) : Number(b.score) - Number(a.score) || a.symbol.localeCompare(b.symbol)), [scores, search, status, threshold, sort]);
  useEffect(() => setPage(1), [search, status, threshold, sort]);
  const pages = Math.max(1, Math.ceil(filtered.length / 25));
  const visible = filtered.slice((page - 1) * 25, page * 25);
  return <section className="scorecard" aria-labelledby="scorecard-title">
    <div className="section-heading"><div><span className="eyebrow">EXPLORE EVERY RESULT</span><h2 id="scorecard-title">Full scorecard</h2>
      <p>Daily scores update after each scan; the weekly shortlist stays fixed until the next selection week.</p></div>
      <a className="text-link" href="/api/download/scores">Download all scores</a></div>
    <div className="filters"><label><span>Search symbol</span><input type="search" placeholder="e.g. TATATECH" autoComplete="off" value={search} onChange={event => setSearch(event.target.value)} /></label>
      <label><span>Filter status</span><select value={status} onChange={event => setStatus(event.target.value)}>
        <option value="all">All stocks</option><option>Strong candidate</option><option>Watchlist</option><option>Incomplete setup</option><option>Reject</option>
      </select></label><label><span>Minimum score</span><select value={threshold} onChange={event => setThreshold(event.target.value)}><option value="0">All scores</option><option value="70">70+</option><option value="80">80+</option><option value="90">90+</option><option value="95">95+</option></select></label>
      <label><span>Sort</span><select value={sort} onChange={event => setSort(event.target.value)}><option value="score">Score high to low</option><option value="symbol">Symbol A–Z</option><option value="price">Price high to low</option></select></label><span id="row-count">Showing {visible.length} of {filtered.length} matches · {scores.length} scored</span></div>
    <p className="mobile-hint">Swipe the table sideways to see all columns.</p>
    <div className="table-wrap"><table><thead><tr><th>Stock</th><th>Score</th><th>Classification</th><th>Eligibility</th><th>Close / 1D</th><th>RSI</th><th>EMA20 / 50</th><th>Volume</th><th>Breakout</th><th>vs Nifty</th><th>Entry / stop / target</th></tr></thead>
      <tbody>{visible.length ? visible.map((row, index) => <tr key={row.symbol}>
        <td>{(page - 1) * 25 + index + 1}. {row.symbol}{row.company && <small className="company-name">{row.company}</small>}</td><td><strong>{number(row.score)}</strong> / 100</td>
        <td>{row.score >= 95 ? '95+ technical score' : row.score >= 90 ? '90+ technical score' : row.score >= 80 ? '80+ technical score' : row.score >= 70 ? 'Watchlist' : 'Avoid'}</td>
        <td><span className={`status-tag ${row.status === 'Strong candidate' ? 'strong' : row.status === 'Watchlist' ? 'watch' : ''}`}>{row.status}</span></td>
        <td>{currency(row.close)} · {number(row.day_change_pct, 2)}%</td><td>{number(row.rsi14)}</td><td>{currency(row.ema20)} / {currency(row.ema50)}</td><td>{number(row.volume_x, 2)}×</td>
        <td>{row.close > row.breakout_10d ? 'Yes' : 'No'}</td><td>{number(row.relative_10d_pct, 2)} pp</td><td>{currency(row.entry_zone_low)}–{currency(row.entry_zone_high)} / {currency(row.stop)} / {currency(row.target_1r)} / {currency(row.target_2r)}</td>
      </tr>) : <tr><td colSpan="11">No stocks match this filter.</td></tr>}</tbody></table></div>
    <div className="pagination"><button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {pages}</span><button type="button" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button></div>
  </section>;
}

function ResearchLog({ data, refresh }) {
  const [symbol, setSymbol] = useState('');
  const [error, setError] = useState('');
  const watch = data?.watchlist_symbols ?? [];
  const scores = data?.scores ?? [];
  async function change(url, method, body) {
    try {
      const response = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
      const result = await response.json();
      if (!response.ok) throw Error(result.detail || 'Watchlist update failed');
      setError(''); setSymbol(''); refresh();
    } catch (failure) { setError(failure.message); }
  }
  return <section className="research-log" id="research-log"><div className="section-heading"><div><span className="eyebrow">PERSISTENT RESEARCH</span><h2>Watchlist, signals & scans</h2><p>Watchlist persists locally. Signal outcomes stay open until independently verified; no result is inferred from the score.</p></div></div>
    <div className="log-grid"><article className="log-card"><h3>My watchlist</h3><form onSubmit={event => { event.preventDefault(); if (symbol.trim()) change('/api/watchlist', 'POST', { symbol }); }}><input aria-label="NSE symbol" placeholder="Add NSE symbol" value={symbol} onChange={event => setSymbol(event.target.value.toUpperCase())} /><button type="submit">Add</button></form>{error && <p className="input-error">{error}</p>}
      {watch.length ? watch.map(item => { const row = scores.find(record => record.symbol === item); return <div className="log-row" key={item}><span><b>{item}</b><small>{row ? `Score ${number(row.score)} · ${currency(row.close)} · ${row.status}` : 'No verified score in saved scan'}</small></span><button type="button" onClick={() => change(`/api/watchlist/${encodeURIComponent(item)}`, 'DELETE')}>Remove</button></div>; }) : <p className="fine-print">No symbols added.</p>}</article>
      <article className="log-card"><h3>Signal history</h3>{data?.signals?.length ? data.signals.slice(0, 12).map(item => <div className="log-row" key={`${item.date}-${item.symbol}`}><span><b>{item.symbol} · {item.score}/100</b><small>{item.date} · Entry {currency(item.entry)} · Stop {currency(item.stop)} · Target {currency(item.target_2r)}</small></span><span className="status-tag">{item.outcome}</span></div>) : <p className="fine-print">No signals recorded by a verified scan yet.</p>}</article>
      <article className="log-card"><h3>Scan history</h3>{data?.scan_history?.length ? data.scan_history.slice(0, 10).map((item, index) => <div className="log-row" key={`${item.scanned_at}-${index}`}><span><b>{item.status === 'failed' ? 'Failed scan' : item.data_date}</b><small>{item.scanned_at} · {item.status === 'failed' ? item.error : `${item.successful}/${item.attempted} fetched · ${item.eligible} eligible`}</small></span><span>{item.coverage_pct == null ? '—' : `${number(item.coverage_pct, 1)}%`}</span></div>) : <p className="fine-print">No scan history yet.</p>}</article></div>
    <div className="notice">Corporate event calendar is unavailable from the configured free OHLCV source. Check exchange announcements, results, splits and dividends before placing any trade.</div>
  </section>;
}

export default function App() {
  const [data, setData] = useState(null);
  const [accuracyReport, setAccuracyReport] = useState(null);
  const [accuracyError, setAccuracyError] = useState('');
  const [activePage, setActivePage] = useState(() => {
    const requested = window.location.hash.slice(1);
    return PAGES.some(([key]) => key === requested) ? requested : 'overview';
  });
  useEffect(() => {
    const updatePage = () => {
      const requested = window.location.hash.slice(1);
      setActivePage(PAGES.some(([key]) => key === requested) ? requested : 'overview');
      window.scrollTo(0, 0);
    };
    window.addEventListener('hashchange', updatePage);
    return () => window.removeEventListener('hashchange', updatePage);
  }, []);
  useEffect(() => {
    const title = PAGES.find(([key]) => key === activePage)?.[1] ?? 'Overview';
    document.title = `${title} · NSE Swing Scanner`;
  }, [activePage]);
  const [selectedSymbol, setSelectedSymbol] = useState(null);
  const [notice, setNotice] = useState(null);
  const [scanning, setScanning] = useState(false);
  const [scanState, setScanState] = useState(null);

  function acceptData(payload) {
    setData(payload);
    setSelectedSymbol(previous => payload.top10.some(row => row.symbol === previous) ? previous : payload.top10[0]?.symbol ?? null);
  }
  async function refreshData() { try { acceptData(await (await fetch('/api/data', { cache: 'no-store' })).json()); } catch (error) { setNotice({ error: true, text: error.message }); } }
  useEffect(() => {
    fetch('/api/data', { cache: 'no-store' }).then(response => { if (!response.ok) throw Error(`HTTP ${response.status}`); return response.json(); })
      .then(acceptData).catch(error => setNotice({ error: true, text: `Could not load saved results: ${error.message}` }));
  }, []);
  useEffect(() => {
    if (activePage !== 'overview' || !data?.meta?.scanned_at) return;
    const controller = new AbortController();
    setAccuracyReport(null); setAccuracyError('');
    fetch('/api/signal-accuracy', { cache: 'no-store', signal: controller.signal })
      .then(async response => { if (!response.ok) throw Error(`HTTP ${response.status}`); return response.json(); })
      .then(result => { if (!controller.signal.aborted) setAccuracyReport(result); })
      .catch(error => { if (!controller.signal.aborted) setAccuracyError(error.message); });
    return () => controller.abort();
  }, [activePage, data?.meta?.scanned_at]);
  useEffect(() => {
    const refreshSavedResults = async () => {
      if (document.hidden) return;
      try {
        const response = await fetch('/api/data', { cache: 'no-store' });
        if (response.ok) acceptData(await response.json());
      } catch { /* Keep the last verified results until the API is available again. */ }
    };
    const timer = window.setInterval(refreshSavedResults, 120_000);
    document.addEventListener('visibilitychange', refreshSavedResults);
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', refreshSavedResults); };
  }, []);
  useEffect(() => {
    if (!scanning) return;
    const timer = setInterval(async () => {
      try {
        const state = await (await fetch('/api/scan')).json();
        setScanState(state);
        if (state.status !== 'running') {
          setScanning(false);
          if (state.status === 'complete') {
            const payload = await (await fetch('/api/data', { cache: 'no-store' })).json();
            acceptData(payload);
            setNotice({ text: `Scan complete. ${payload.counts.weekly_shortlist} stocks in the weekly shortlist.` });
          } else setNotice({ error: state.status !== 'skipped', text: state.error || 'Scan failed; saved results were kept.' });
        }
      } catch (error) { setScanning(false); setNotice({ error: true, text: error.message }); }
    }, 3000);
    return () => clearInterval(timer);
  }, [scanning]);
  async function runScan() {
    setScanning(true); setNotice({ text: 'Downloading and scoring Nifty 500 stocks. This can take about a minute.' });
    try {
      const response = await fetch('/api/scan', { method: 'POST' });
      const payload = await response.json();
      if (!response.ok) throw Error(payload.detail ?? `HTTP ${response.status}`);
      setScanState(payload);
    } catch (error) { setScanning(false); setNotice({ error: true, text: error.message }); }
  }

  const meta = data?.meta ?? {};
  const counts = data?.counts ?? {};
  const top10 = data?.top10 ?? [];
  const quality = data?.quality ?? {};
  const selected = top10.find(row => row.symbol === selectedSymbol);
  const pageInfo = PAGES.find(([key]) => key === activePage) ?? PAGES[0];
  return <div className="shell app-shell">
    <aside className="app-sidebar" aria-label="Primary navigation">
      <div className="sidebar-heading"><span className="brand-mark">N</span><div><strong>NSE Swing</strong><small>Research workspace</small></div></div>
      <span className="sidebar-label">WORKSPACE</span>
      <label className="mobile-page-select"><span>Page</span><select aria-label="Choose dashboard page" value={activePage} onChange={event => { window.location.hash = event.target.value; }}>
        {PAGES.map(([key, title]) => <option value={key} key={key}>{title}</option>)}
      </select></label>
      <nav className="section-nav" aria-label="Dashboard pages">{PAGES.map(([key, title], index) =>
        <a href={`#${key}`} key={key} className={activePage === key ? 'active' : ''} aria-current={activePage === key ? 'page' : undefined}>
          <span className="nav-index">{String(index + 1).padStart(2, '0')}</span><span>{title}</span>
        </a>)}</nav>
      <div className="sidebar-foot"><b>Research only</b><span>No orders are placed from this dashboard.</span></div>
    </aside>
    <div className="app-workspace">
    <header className="topbar"><div className="brand"><span className="brand-mark">N</span><span>NSE <strong>Swing Scanner</strong><small>Research dashboard</small></span></div>
      <div className="topbar-actions"><span className="schedule">● Weekdays · 5:00 PM IST</span><button className="button button-primary" type="button" disabled={scanning} onClick={runScan}>{scanning ? 'Scanning…' : 'Run fresh scan'}</button></div></header>
    <main className="page-content">
      <div className="page-intro"><div><span className="eyebrow">NSE SCANNER / {pageInfo[1].toUpperCase()}</span><h1>{pageInfo[1]}</h1><p>{pageInfo[2]}</p></div><div className="page-data-date"><span>Last verified scan</span><strong>{dateLabel(meta.data_date)}</strong><small>{(meta.freshness ?? 'unknown').replaceAll('_', ' ')}</small></div></div>
      {activePage === 'overview' && <>
      <ActionCenter meta={meta} portfolio={data?.weekly_portfolio} top10={top10} scores={data?.scores ?? []} settings={data?.settings} trades={data?.trade_history ?? []} basketBacktest={data?.basket_backtest} accuracyReport={accuracyReport} accuracyError={accuracyError} refresh={refreshData} />
      <section className="hero" aria-labelledby="hero-title"><div className="hero-copy"><span className="eyebrow">CASH EQUITY · 3–5 TRADING DAYS</span>
        <h1 id="hero-title">The strongest setups,<br /><em>explained clearly.</em></h1>
        <p>Daily Nifty 500 screening with a transparent 100-point score. See why a stock qualified, what could invalidate the setup, and how much cash risk it implies.</p>
        <div className="hero-badges"><span>Top 10 maximum</span><span>Minimum 80 / 100</span><span>1% risk budget</span><span>2R target</span></div></div>
        <div className="hero-status"><span className="status-label">{meta.verified ? 'VERIFIED SAVED SCAN' : 'UNVERIFIED SAVED DATA'}</span><strong>{dateLabel(meta.data_date)}</strong><span>Freshness: {(meta.freshness ?? 'unknown').replaceAll('_', ' ')}</span>
          <span>{meta.scanned_at ? `Scanned ${new Date(meta.scanned_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' })} IST` : 'Waiting for results'}</span>
          <div className="status-line" /><span>Source: {meta.data_source}</span><span>Coverage {number(quality.coverage_pct, 2)}% · Success {quality.successful ?? '—'} · Failed {quality.failed ?? '—'} · Missing candles {quality.missing_candles ?? '—'}</span><span>Broker connection: later phase</span></div></section>
      </>}
      {notice && <div className={`notice${notice.error ? ' error' : ''}`} role="status" aria-live="polite">{notice.text}</div>}
      {scanning && <div className="notice" role="status">Scan {scanState?.phase ?? 'starting'} · {scanState?.processed ?? 0} / {scanState?.total || '…'} symbols</div>}
      {meta.shortlist_is_historical && data && !['overview', 'portfolio'].includes(activePage) && <div className="notice error" role="alert">NO VERIFIED CURRENT TRADE SIGNAL. Saved scorecard covers {quality.successful ?? counts.scored} symbols; freshness is {meta.freshness?.replaceAll('_', ' ')}. Historical shortlist is shown for research only.</div>}
      {activePage === 'overview' && <><section className="metrics" id="overview" aria-label="Scan overview">
        <div className="metric"><span>{meta.shortlist_is_historical ? 'Historical shortlist' : 'Weekly shortlist'}</span><strong>{counts.weekly_shortlist ?? '—'}</strong><small>Selected from {dateLabel(meta.shortlist_data_date)}</small></div>
        <div className="metric"><span>Eligible in verified scan</span><strong>{counts.eligible_today ?? '—'}</strong><small>All rules + score ≥80</small></div>
        <div className="metric"><span>Stocks scored</span><strong>{counts.scored ?? '—'}</strong><small>Usable Nifty 500 history</small></div>
        <div className="metric"><span>70–79 score band</span><strong>{counts.watchlist ?? '—'}</strong><small>From saved scorecard</small></div>
      </section>
      <section className="metrics" aria-label="Portfolio overview"><div className="metric"><span>Market regime</span><strong>{data?.market_regime?.name ?? 'Unavailable'}</strong><small>{data?.market_regime?.reason ?? 'Index trends and verified breadth'}</small></div><div className="metric"><span>Weekly portfolio status</span><strong>{data?.weekly_portfolio?.classification ?? 'NO TRADE'}</strong><small>{data?.weekly_portfolio?.status?.replaceAll('_',' ') ?? 'No saved portfolio'}</small></div><div className="metric"><span>95+ scored stocks</span><strong>{(data?.scores ?? []).filter(row => row.score >= 95).length}</strong><small>{meta.verified ? 'Verified scan' : 'Unverified saved scorecard'}</small></div><div className="metric"><span>Historical positive basket weeks</span><strong>{data?.strategy_analytics?.weekly_metrics?.positive_weeks ?? '—'} / {data?.strategy_analytics?.weekly_metrics?.portfolios ?? '—'}</strong><small>Backtest result, not future probability</small></div></section>
      <div className="overview-links"><a href="#candidates"><b>Explore candidates</b><span>Top 10 setups and detailed stock analysis</span></a><a href="#portfolio"><b>Review portfolio</b><span>Selection, capital allocation and planned risk</span></a><a href="#accuracy"><b>Check signal accuracy</b><span>Saved 95+ outcomes and actual backtest evidence</span></a></div></>}
      {activePage === 'candidates' && <>
      <div className="section-heading" id="bullish-stocks"><div><span className="eyebrow">WEEKLY SHORTLIST</span><h2>Top 10 candidates</h2>
        <p>{meta.selection_week ? `Selected from ${dateLabel(meta.shortlist_data_date)} for week starting ${dateLabel(meta.selection_week)}. ${meta.shortlist_is_historical ? 'Historical reference only; no verified trade today.' : 'The list stays fixed through the week.'}` : 'Friday’s close sets the following week’s shortlist. No eligible stock is forced into the list.'}</p></div>
        <a className="text-link" href="/api/download/top10">Download CSV</a></div>
      <div className="shortlist-layout"><div className="stock-list" aria-label="Weekly stock shortlist">
        {top10.length ? top10.map((stock, index) => <button className={`stock-item${stock.symbol === selectedSymbol ? ' active' : ''}`} type="button" key={stock.symbol}
          aria-pressed={stock.symbol === selectedSymbol} onClick={() => setSelectedSymbol(stock.symbol)}>
          <span className="rank">{String(index + 1).padStart(2, '0')}</span><span className="name">{stock.symbol}<small>Close {currency(stock.close)} · RSI {number(stock.rsi14)}</small></span>
          <span className="score-pill">{number(stock.score, 0)}</span></button>)
          : <div className="empty"><b>NO TRADE</b><p>No stock passes every rule with a score of at least 80 on the verified scan.</p></div>}
      </div><StockDetail stock={selected} historical={meta.shortlist_is_historical} /></div>
      <section className="guide" aria-labelledby="guide-title"><div className="section-heading"><div><span className="eyebrow">HOW TO READ THE RESULT</span><h2 id="guide-title">Rules behind the score</h2></div></div>
        <div className="guide-grid">{rules.map(([title, description]) => <div key={title}><b>{title}</b><p>{description}</p></div>)}</div></section>
      <Scorecard scores={data?.scores ?? []} />
      </>}
      {activePage === 'portfolio' && <><WeeklySetupReview top10={top10} meta={meta} portfolio={data?.weekly_portfolio} settings={data?.settings} /><WeeklyPortfolioBuilder portfolio={data?.weekly_portfolio} settings={data?.settings} /><BasketPlanner top10={top10} historical={meta.shortlist_is_historical} backtest={data?.basket_backtest} /></>}
      {activePage === 'weekly' && <WeeklyComparison reviewArchive={data?.weekly_review_archive} analytics={data?.strategy_analytics} latestScores={data?.scores ?? []} latestMeta={meta} />}
      {activePage === 'accuracy' && <Accuracy basketBacktest={data?.basket_backtest} />}
      {activePage === 'market' && <MarketAnalysis market={data?.market} />}
      {activePage === 'backtests' && <Backtesting initialSummary={data?.backtest} initialBasketSummary={data?.basket_backtest} initialOptimizedSummary={data?.optimized_backtest} comparisonSummaries={data?.comparison_backtests} />}
      {activePage === 'analytics' && <StrategyAnalytics analytics={data?.strategy_analytics} />}
      {activePage === 'trades' && <TradeHistory trades={data?.trade_history} refresh={refreshData} />}
      {activePage === 'research' && <ResearchLog data={data} refresh={refreshData} />}
      {activePage === 'settings' && <PortfolioSettings settings={data?.settings} refresh={refreshData} />}
      <footer>Research screen only. Prices and planned levels can change. No trades are placed from this dashboard. Confirm live price, liquidity, events, and risk before acting.</footer>
    </main>
    </div>
  </div>;
}
