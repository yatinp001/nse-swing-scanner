import React, { useState } from 'react';
import { assessNewBuy } from './actionRules.js';
import { assessEntryPrice } from './entryMath.js';
import { AccuracySummary } from './Accuracy.jsx';

const rupees = value => value == null ? '—' : `₹${Number(value).toLocaleString('en-IN', { maximumFractionDigits: 2, minimumFractionDigits: 2 })}`;
const today = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
const scanTime = value => value ? new Date(value).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' IST' : '—';
const nextWeekday = value => {
  if (!value) return '—';
  const localDate = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(value));
  const day = new Date(`${localDate}T00:00:00Z`);
  do { day.setUTCDate(day.getUTCDate() + 1); } while ([0, 6].includes(day.getUTCDay()));
  return day.toISOString().slice(0, 10);
};

function rejectionLabel(reason, minimumScore) {
  if (!reason) return 'Not selected by the portfolio risk checks';
  if (reason.startsWith('Score below portfolio minimum')) return `Score below the ${minimumScore}-point entry threshold`;
  if (reason === 'Trailing expected net return non-positive')
    return 'The stock’s historical five-session average was not positive after estimated costs';
  return reason;
}

function dailyBlockers(stock) {
  const reasons = [];
  if (!(stock.close > stock.ema20 && stock.close > stock.ema50)) reasons.push('price below a required EMA');
  if (!(stock.rsi14 >= 55 && stock.rsi14 <= 68)) reasons.push('RSI outside 55–68');
  if (!(stock.volume_x >= 1.5)) reasons.push('volume below 1.5×');
  if (!(stock.close > stock.breakout_10d)) reasons.push('10-day breakout unconfirmed');
  if (!(stock.relative_10d_pct > 0)) reasons.push('weaker than Nifty');
  if (!stock.macd_ok) reasons.push('MACD confirmation missing');
  if (!stock.liquidity_ok) reasons.push('liquidity below ₹1 crore/day');
  if (!stock.risk_ok) reasons.push(Number(stock.risk_pct) > 8
    ? `stop ${Number(stock.risk_pct).toFixed(2)}% away (maximum 8%)`
    : 'older resistance lies before the 1:2 target');
  return reasons;
}

function holdingAction(trade, fresh) {
  if (trade.latest_action === 'EXIT_ALERT') return { label: 'EXIT ALERT', tone: 'exit', detail: trade.latest_reason };
  if (trade.latest_action === 'CHECK_EXECUTION') return { label: 'CHECK BROKER ORDER', tone: 'check', detail: trade.latest_reason };
  if (trade.latest_action === 'PLAN_MISSING' || !trade.stop_price || !trade.target_price)
    return { label: 'STOP / TARGET MISSING', tone: 'check', detail: 'This holding cannot receive a complete exit review.' };
  if (!fresh || trade.latest_action !== 'HOLD')
    return { label: 'NEW SCAN PENDING', tone: 'check', detail: 'No current Hold or Exit decision. Keep your broker stop-loss active.' };
  return { label: 'HOLD', tone: 'hold', detail: 'No exit rule triggered at the last completed close.' };
}

export default function ActionCenter({ meta = {}, portfolio, top10 = [], scores = [], settings, trades = [], basketBacktest, accuracyReport, accuracyError, refresh }) {
  const [purchase, setPurchase] = useState(null);
  const [message, setMessage] = useState('');
  const [checkSymbol, setCheckSymbol] = useState('');
  const [checkPrice, setCheckPrice] = useState('');
  const fresh = meta.verified && meta.freshness === 'last_completed_session';
  const validated = portfolio?.diagnostics?.validated === true;
  const minimumScore = settings?.config?.minimum_score ?? 95;
  const latestBySymbol = new Map(scores.map(row => [row.symbol, row]));
  const weeklyBySymbol = new Map(top10.map(row => [row.symbol, row]));
  const reviewedPicks = (portfolio?.positions ?? []).map(position => ({ position,
    review: assessNewBuy(position, latestBySymbol.get(position.symbol), meta.data_date,
      minimumScore, weeklyBySymbol.get(position.symbol)) }));
  const readyPicks = reviewedPicks.filter(item => item.review.allowed);
  const sameWeek = portfolio?.week_start && portfolio.week_start === meta.selection_week;
  const ready = fresh && sameWeek && validated && readyPicks.length > 0 &&
    ['STRONG PORTFOLIO SETUP', 'MODERATE PORTFOLIO SETUP'].includes(portfolio?.classification);
  const currentWatchlist = fresh ? top10.filter(row => row.selection_week === meta.selection_week).slice(0, 10) : [];
  const currentHighScores = fresh ? scores.filter(row => Number(row.score) >= 95)
    .sort((a, b) => Number(b.score) - Number(a.score) || a.symbol.localeCompare(b.symbol)) : [];
  const checkedStock = currentWatchlist.find(row => row.symbol === checkSymbol) ?? currentWatchlist[0];
  const entryCheck = assessEntryPrice(checkedStock, checkPrice);
  const rejections = portfolio?.diagnostics?.rejections ?? {};
  const holdings = trades.filter(item => item.status === 'open' && item.trade_type === 'manual');
  const scanDate = meta.data_date
    ? new Date(`${meta.data_date}T12:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
    : null;
  const setupMessage = !scanDate ? 'Waiting for verified market data. New entries are unavailable.'
    : !fresh ? `The last verified scan is from ${scanDate}. A current scan is required before reviewing new entries.`
    : portfolio?.classification === 'NO TRADE' || !portfolio ? `${currentWatchlist.length} research candidate${currentWatchlist.length === 1 ? '' : 's'} found. None passed the portfolio risk and return checks. Do not place a new Buy order from this list.`
    : !validated ? 'The current setup does not meet the historical validation requirements.'
    : !sameWeek ? 'The saved portfolio belongs to an earlier selection week.'
    : !readyPicks.length ? 'The saved weekly picks no longer meet the latest daily entry rules.'
    : 'Confirm the live price is within the buy zone before placing an order.';

  async function savePurchase(event) {
    event.preventDefault();
    try {
      const response = await fetch('/api/trade-history', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ symbol: purchase.symbol, trade_type: 'manual', entry_date: purchase.entry_date,
          entry_price: Number(purchase.entry_price), quantity: Number(purchase.quantity),
          stop_price: Number(purchase.stop_price), target_price: Number(purchase.target_price),
          signal_week: portfolio.week_start }) });
      const result = await response.json();
      if (!response.ok) throw Error(result.detail ?? 'Could not save this holding');
      setPurchase(null); setMessage(`${result.symbol} saved. Daily scans will check its stop, target and trend.`); refresh();
    } catch (error) { setMessage(error.message); }
  }

  return <section className="action-center" aria-labelledby="action-title">
    <div className="action-heading"><div><span className="eyebrow">DECISION CENTER</span><h2 id="action-title">Today's trading status</h2><p>Approved entries and updates for positions you have recorded.</p></div></div>
    <div className="action-grid">
      <article className="action-panel action-panel--setups"><span className="action-kicker">NEW TRADE SETUPS</span><h3 className={ready ? 'action-buy' : 'action-wait'}>{ready ? 'Approved setups available' : 'No approved entries'}</h3><p>{setupMessage}</p>
        {ready ? <div className="action-picks">{readyPicks.map(({ position: item }) => { const stock = top10.find(row => row.symbol === item.symbol); return <div className="action-pick" key={item.symbol}><strong>{item.symbol}</strong><small>Latest score data: {meta.data_date} · Scan available: {scanTime(meta.scanned_at)}</small><small>Earliest next weekday to review entry: {nextWeekday(meta.scanned_at)} · confirm NSE trading day and broker price</small><div><span>Buy zone</span><b>{stock?.entry_zone_low != null ? `${rupees(stock.entry_zone_low)}–${rupees(stock.entry_zone_high)}` : rupees(item.entry_reference)}</b></div><div><span>Stop-loss</span><b>{rupees(item.stop)}</b></div><div><span>Sell target</span><b>{rupees(item.target2)}</b></div><div><span>Max shares</span><b>{item.quantity}</b></div><button type="button" onClick={() => { setMessage(''); setPurchase({ symbol: item.symbol, entry_date: today(), entry_price: item.entry_reference, quantity: item.quantity, stop_price: item.stop, target_price: item.target2 }); }}>I already bought this</button></div>; })}</div>
          : <><a href="#portfolio" className="text-link">Review weekly candidates <span aria-hidden="true">→</span></a>{fresh && validated && sameWeek && reviewedPicks.length > 0 && <div className="withdrawn-picks">{reviewedPicks.filter(item => !item.review.allowed).map(({position, review}) => <p key={position.symbol}><b>{position.symbol}:</b> {review.reason}</p>)}</div>}</>}
      </article>
      <article className="action-panel action-panel--holdings"><span className="action-kicker">OPEN POSITIONS</span><h3>{holdings.length ? `${holdings.length} open position${holdings.length === 1 ? '' : 's'}` : 'No positions recorded'}</h3>
        {holdings.length ? <div className="action-holdings">{holdings.map(trade => { const action = holdingAction(trade, fresh && trade.review_date === meta.data_date); return <div className="holding-row" key={trade.id}><div><b>{trade.symbol}</b><small>{trade.quantity} shares · Bought {rupees(trade.entry_price)} · SL {rupees(trade.stop_price)} · Target {rupees(trade.target_price)}</small><small>Last review: {trade.review_date ?? 'none'}</small></div><div><span className={`action-pill ${action.tone}`}>{action.label}</span><small>{action.detail}</small></div></div>; })}</div>
          : <p>After buying through your broker, add the position here with its stop-loss and target. Daily scans will review it for exit alerts.</p>}
        <a href="#trades" className="text-link">Manage positions <span aria-hidden="true">→</span></a>
      </article>
    </div>
    <AccuracySummary report={accuracyReport} basketBacktest={basketBacktest} error={accuracyError} />
    {!ready && <div className="action-evidence"><strong>Why there is no Buy instruction</strong><p>{portfolio?.diagnostics?.reason ?? 'No approved portfolio is available.'} The 95+ score measures technical conditions; the accuracy record above shows what happened after earlier signals.</p><a href="#accuracy">See stock-by-stock outcomes and evidence →</a></div>}
    {!ready && currentHighScores.length > 0 && <div className="action-highscores"><div className="action-highscores-title"><strong>Latest 95+ scores: why they are not Buy setups</strong><span>Data {meta.data_date}</span></div><div className="action-highscores-grid">{currentHighScores.map(stock => { const reasons = dailyBlockers(stock); return <div key={stock.symbol}><b>{stock.symbol} · {Number(stock.score).toFixed(1)}/100</b><span>{reasons.length ? reasons.join(' · ') : rejections[stock.symbol] ?? 'Technical checks pass; portfolio approval and validation still required'}</span></div>; })}</div><p>Scores are technical points. Stop distance, resistance, portfolio risk and historical validation are additional Buy checks.</p></div>}
    {!ready && currentWatchlist.length > 0 && <details className="action-watchlist"><summary>Explore {currentWatchlist.length} research candidates · none approved to Buy</summary><div className="action-watchlist-heading"><div><span className="action-kicker">LATEST VERIFIED SCAN</span><h3>Weekly technical shortlist</h3><p>These stocks passed the scanner's technical rules. None is an approved Buy setup.</p></div><span className="watchlist-count">{currentWatchlist.length} candidates · 0 approved</span></div>
      <div className="action-watchlist-list">{currentWatchlist.map(stock => { const latest = latestBySymbol.get(stock.symbol); return <div className="action-watchlist-row" key={stock.symbol}>
        <div className="watchlist-stock"><strong>{stock.symbol}</strong><span>Weekly saved score {stock.score}/100 · {meta.shortlist_data_date ?? stock.date}</span><span className={latest?.eligible ? 'watchlist-latest' : 'watchlist-latest failed'}>{latest ? `Latest daily ${latest.date}: ${latest.score}/100 · ${latest.eligible ? 'scanner rules pass' : 'scanner rules fail'}` : 'Latest daily score unavailable'}</span></div>
        <div className="watchlist-levels"><span>Reference zone <b>{stock.entry_zone_low != null && stock.entry_zone_high != null ? `${rupees(stock.entry_zone_low)}–${rupees(stock.entry_zone_high)}` : '—'}</b></span><span>Stop <b>{rupees(stock.stop)}</b></span><span>1R level <b>{rupees(stock.target_1r)}</b></span><span>2R level <b>{rupees(stock.target_2r)}</b></span></div>
        <div className="watchlist-reason"><span>NOT APPROVED</span><small>{rejectionLabel(rejections[stock.symbol], minimumScore)}</small>{latest && !latest.eligible && <small>Latest daily check: {latest.volume_x < 1.5 ? `volume ${latest.volume_x}× (needs 1.5×)` : 'volume passed'}{latest.close <= latest.breakout_10d ? ` · close ${rupees(latest.close)} below breakout ${rupees(latest.breakout_10d)}` : ''}.</small>}</div>
      </div>; })}</div>
      <div className="entry-check"><div><span className="action-kicker">PRICE CHECK</span><h4>Has the planned move already happened?</h4><p>Enter the current price shown by your broker. This comparison does not change the saved recommendation.</p></div><div className="entry-check-controls"><label>Stock<select value={checkedStock?.symbol ?? ''} onChange={event => { setCheckSymbol(event.target.value); setCheckPrice(''); }}>{currentWatchlist.map(stock => <option key={stock.symbol} value={stock.symbol}>{stock.symbol}</option>)}</select></label><label>Current broker price (₹)<input type="number" min="0.01" step="0.01" inputMode="decimal" value={checkPrice} onChange={event => setCheckPrice(event.target.value)} placeholder="Enter price" /></label></div>
        {entryCheck && <div className="entry-check-result" role="status"><span>Move from scan close <b>{entryCheck.moveR >= 0 ? '+' : ''}{entryCheck.moveR.toFixed(2)}R</b></span><span>Remaining reward / risk <b>{entryCheck.remainingRewardRisk == null ? '—' : `1 : ${entryCheck.remainingRewardRisk.toFixed(2)}`}</b></span><p>{entryCheck.reachedTwoR ? 'The saved 2R level has already been reached.' : entryCheck.reachedOneR ? 'The saved 1R level has already been reached.' : entryCheck.aboveZone ? 'Price is above the saved entry zone.' : entryCheck.belowStop ? 'Price is at or below the saved stop.' : 'Price is within or below the reference zone.'} This stock remains unapproved by the portfolio checks.</p></div>}
      </div><p className="watchlist-note">Reference prices come from the verified scan; they are not live quotes or order instructions. {!validated && 'The portfolio strategy has not passed independent out-of-sample validation, so Buy cards remain disabled. '}<a href="#weekly">View daily 95+ signal dates →</a></p>
    </details>}
    <div className="action-process"><strong>HOW IT WORKS</strong><ol><li>Review approved setups</li><li>Place orders with your broker</li><li>Record filled positions</li><li>Check daily position alerts</li></ol></div>
    {purchase && <form className="purchase-form" onSubmit={savePurchase}><h3>Record your completed buy: {purchase.symbol}</h3><p>This saves a holding for daily reviews; it does not place an order.</p><div className="purchase-fields"><label>Buy date<input type="date" value={purchase.entry_date} onChange={event => setPurchase({ ...purchase, entry_date: event.target.value })} required /></label><label>Actual buy price (₹)<input type="number" min="0.01" step="0.01" value={purchase.entry_price} onChange={event => setPurchase({ ...purchase, entry_price: event.target.value })} required /></label><label>Shares<input type="number" min="1" step="1" value={purchase.quantity} onChange={event => setPurchase({ ...purchase, quantity: event.target.value })} required /></label><label>Stop-loss (₹)<input type="number" min="0.01" step="0.01" value={purchase.stop_price} onChange={event => setPurchase({ ...purchase, stop_price: event.target.value })} required /></label><label>Sell target (₹)<input type="number" min="0.01" step="0.01" value={purchase.target_price} onChange={event => setPurchase({ ...purchase, target_price: event.target.value })} required /></label></div><div className="purchase-actions"><button className="button button-primary" type="submit">Save my holding</button><button type="button" onClick={() => setPurchase(null)}>Cancel</button></div></form>}
    {message && <p role="status" className="action-message">{message}</p>}
    <p className="action-disclaimer">Exit alerts use completed daily candles. Check your broker order and current quote before acting; this app cannot see or execute broker orders. Technical details remain in Bullish stocks, Portfolio builder and Analytics.</p>
  </section>;
}
