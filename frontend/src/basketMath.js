export function planBasket(top10, { capital, allocationPct, riskPct, maxPositions }) {
  const cash = Number(capital), allocation = Number(allocationPct), risk = Number(riskPct), slots = Number(maxPositions);
  const valid = Number.isFinite(cash) && cash > 0 && Number.isFinite(allocation) && allocation > 0 && allocation <= 100 &&
    Number.isFinite(risk) && risk > 0 && risk <= 5 && Number.isInteger(slots) && slots >= 1 && slots <= 5 && allocation * slots <= 100;
  const candidates = valid ? top10.filter(row => row.eligible === true && Number(row.score) >= 95) : [];
  const calculated = candidates.map(row => {
    const entry = Number(row.close), stop = Number(row.stop), target = Number(row.target_2r);
    const estimatedEntry = entry * 1.001, estimatedStop = stop * .999, estimatedTarget = target * .999;
    const lossPerShare = estimatedEntry - estimatedStop + (estimatedEntry + estimatedStop) * .0015;
    const profitPerShare = estimatedTarget - estimatedEntry - (estimatedEntry + estimatedTarget) * .0015;
    const quantity = entry > stop && target > entry && lossPerShare > 0 ? Math.max(0, Math.min(
      Math.floor(cash * risk / 100 / lossPerShare),
      Math.floor(cash * allocation / 100 / (estimatedEntry * 1.0015)))) : 0;
    return { ...row, quantity, investment: quantity * estimatedEntry * 1.0015,
      plannedLoss: quantity * lossPerShare, potentialProfit: quantity * profitPerShare,
      netRiskReward: lossPerShare > 0 ? profitPerShare / lossPerShare : null,
      breakeven: estimatedEntry * 1.0015 / (.999 * .9985) };
  });
  const executable = calculated.filter(row => row.quantity > 0).slice(0, slots);
  const positions = executable;
  const invested = executable.reduce((total, row) => total + row.investment, 0);
  const totalRisk = executable.reduce((total, row) => total + row.plannedLoss, 0);
  const allWin = executable.reduce((total, row) => total + row.potentialProfit, 0);
  const outcomes = executable.length === 5 ? executable.flatMap((a, i) => executable.slice(i + 1).map(b => {
    const losers = new Set([a.symbol, b.symbol]);
    return executable.reduce((total, row) => total + (losers.has(row.symbol) ? -row.plannedLoss : row.potentialProfit), 0);
  })) : [];
  return { valid, slots, candidates, positions, executableCount: executable.length, invested, totalRisk, allWin,
    worstThreeWin: outcomes.length ? Math.min(...outcomes) : null };
}
