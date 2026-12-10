"""Illustrative NSE equity-delivery fees from Zerodha's published schedule.

Reference: https://www.zerodha.com/charges (checked 2026-11-23).
Broker-specific rounding and contract-note aggregation can change the final amount.
"""

from __future__ import annotations


SOURCE = "https://www.zerodha.com/charges"


def estimate_delivery_fees(entry: float, exit_price: float, quantity: int,
                           brokerage_per_order: float = 0.0,
                           dp_sell_charge: float = 15.34) -> dict:
    if entry <= 0 or exit_price <= 0 or quantity < 1 or brokerage_per_order < 0 or dp_sell_charge < 0:
        raise ValueError("Prices and quantity must be positive; charges cannot be negative")
    buy, sell = entry * quantity, exit_price * quantity
    turnover = buy + sell
    brokerage = brokerage_per_order * 2
    stt = turnover * .001
    exchange = turnover * .0000307
    sebi = turnover * (10 / 10_000_000)
    ipft = turnover * (.01 / 10_000_000)
    gst = (brokerage + exchange + sebi + ipft) * .18
    stamp = buy * .00015
    dp = dp_sell_charge
    total = brokerage + stt + exchange + sebi + ipft + gst + stamp + dp
    return {"broker_profile": "Zerodha NSE equity delivery reference",
            "source": SOURCE, "as_of": "2026-11-23",
            "buy_value": round(buy, 2), "sell_value": round(sell, 2),
            "brokerage": round(brokerage, 2), "stt": round(stt, 2),
            "exchange_transaction": round(exchange, 2), "sebi": round(sebi, 2),
            "ipft": round(ipft, 2), "gst": round(gst, 2), "stamp_duty": round(stamp, 2),
            "dp_on_sell": round(dp, 2), "total_estimated_fees": round(total, 2),
            "gross_pnl": round(sell - buy, 2),
            "net_pnl_before_slippage": round(sell - buy - total, 2),
            "note": "Reference only; actual broker, rounding, DP charges and taxes may differ. Slippage excluded."}
