"""Offline, daily, long-only spot portfolio simulator. No order or network API.

Only closed bars are supplied to the strategy. Target weights are filled at
one or two daily opens later with explicitly supplied hypothetical costs.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from math import fsum, isfinite, sqrt
from statistics import mean, stdev
from types import MappingProxyType

from .data import validate_candle


def number(value, name, minimum=0, maximum=None):
    if type(value) not in (int, float) or abs(value) > 1e100 or not isfinite(value):
        raise ValueError(f"{name} must be finite numeric within ±1e100")
    if value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"{name} out of range")
    return float(value)


def validate_grid(series):
    """Require identical, increasing, contiguous UTC midnights; no filling."""
    if not isinstance(series, Mapping) or not series:
        raise ValueError("nonempty instrument mapping required")
    if any(not isinstance(k, str) or not k for k in series):
        raise ValueError("invalid instrument ID")
    grid = None
    for rows in series.values():
        if not isinstance(rows, (list, tuple)) or not rows:
            raise ValueError("nonempty candle sequence required")
        dates = []
        prev = None
        for row in rows:
            if not isinstance(row, Mapping):
                raise ValueError("invalid candle")
            validate_candle(row)
            stamp = row["timestamp"]
            t = datetime.fromisoformat(stamp[:-1] + "+00:00")
            if stamp != t.strftime("%Y-%m-%dT00:00:00Z") or t.hour or t.minute or t.second or t.microsecond:
                raise ValueError("UTC daily midnight required")
            if prev is not None and t - prev != timedelta(days=1):
                raise ValueError("duplicate, gap or out-of-order candle")
            prev = t
            for key in ("open", "high", "low", "close"):
                if not number(row[key], key) > 0:
                    raise ValueError("positive price required")
            dates.append(stamp)
        if grid is None:
            grid = dates
        elif dates != grid:
            raise ValueError("instrument grids differ")
    return tuple(grid)


def checked_weights(weights, symbols, cap):
    if weights is None:
        return None  # explicitly hold inventory, not rebalance
    if not isinstance(weights, Mapping) or set(weights) - set(symbols):
        raise ValueError("unknown weight instrument")
    result = {s: number(weights.get(s, 0), "weight", 0, cap) for s in symbols}
    total = fsum(result.values())
    if total > 1 + 1e-12:
        raise ValueError("leverage prohibited")
    if total > 1:
        result = {s: w / total for s, w in result.items()}
    return result


def rebalance(cash, qty, prices, weights, fee, slip):
    """Solve target weights against post-cost open NAV, then sell before buy."""
    values = {s: qty[s] * prices[s] for s in qty}
    nav = fsum([cash, *values.values()])
    if not isfinite(nav) or nav <= 0:
        raise ValueError("open NAV outside supported range")
    buy_cost = (1 + slip) * (1 + fee) - 1
    sell_cost = 1 - (1 - slip) * (1 - fee)

    def cost_at(n):
        return fsum((max(0, weights[s]*n-values[s])*buy_cost
                     + max(0, values[s]-weights[s]*n)*sell_cost) for s in qty)

    lo, hi = 0.0, nav
    for _ in range(70):
        mid = (lo + hi) / 2
        if mid + cost_at(mid) > nav:
            hi = mid
        else:
            lo = mid
    target = {s: weights[s]*lo/prices[s] for s in qty}
    if any(not isfinite(q) for q in target.values()):
        raise ValueError("position outside supported range")
    trades = []
    for side in (-1, 1):
        for s in qty:
            delta = target[s] - qty[s]
            if abs(delta)*prices[s] <= nav*1e-14 or delta * side <= 0:
                continue
            fill = prices[s] * (1 + side*slip)
            amount = abs(delta)
            charge = amount * fill * fee
            cash -= delta*fill + charge
            qty[s] = target[s]
            trades.append({"instrument": s, "side": "buy" if side == 1 else "sell",
                           "quantity": amount, "open_price": prices[s], "fill_price": fill,
                           "notional": amount*prices[s], "fee": charge,
                           "slippage": amount*abs(fill-prices[s])})
    if cash < -max(1e-9, nav*1e-12):
        raise ArithmeticError("cash deficit after rebalance")
    return max(0.0, cash), trades, nav


def metrics(initial, ledger, trades):
    equity = [initial] + [r["equity"] for r in ledger]
    returns = [b/a-1 for a,b in zip(equity, equity[1:])]
    if any(not isfinite(r) or abs(r) > 1e150 for r in returns):
        raise ValueError("daily return outside supported range")
    peak = initial
    peak_index = 0
    trough_dd = 0.0
    longest_recovery = 0
    for i, value in enumerate(equity):
        if value >= peak:
            if i > peak_index:
                longest_recovery = max(longest_recovery, i-peak_index if equity[i-1] < peak else 0)
            peak, peak_index = value, i
        trough_dd = max(trough_dd, 1-value/peak)
    n = len(returns)
    avg = mean(returns)
    std = stdev(returns) if n > 1 else 0
    downside = sqrt(mean(min(0, r)**2 for r in returns))
    def annual(calc):
        if n < 365:
            return None
        try:
            value = calc()
        except ArithmeticError:
            return None
        return value if isfinite(value) else None

    total = equity[-1]/initial - 1
    return {
        "days": n, "total_return": total if isfinite(total) else None,
        "annualized_return": annual(lambda: (equity[-1]/initial)**(365/n)-1),
        "annualized_volatility": annual(lambda: std*sqrt(365)),
        "sharpe_zero_rf": annual(lambda: avg/std*sqrt(365)),
        "sortino_zero_target": annual(lambda: avg/downside*sqrt(365)),
        "max_drawdown": trough_dd,
        "longest_completed_recovery_days": longest_recovery,
        "current_underwater_days": n-peak_index if equity[-1]<peak else 0,
        "mean_invested_fraction": mean(r["invested_fraction"] for r in ledger),
        "gross_turnover": fsum(r["turnover"] for r in ledger),
        "fees": fsum(t["fee"] for t in trades),
        "slippage": fsum(t["slippage"] for t in trades),
        "trade_count": len(trades),
    }


def simulate(series, signal, *, initial_cash, fee_bps, slippage_bps,
             max_position_weight=1.0, start=None, end=None, warmup=0, delay=0,
             history_mode=None):
    """Signal(history) returns targets or None to hold; history contains only closes.

    First session starts in cash. The final signal is intentionally not called
    because it cannot be executed in-window. Results are marked research-only.
    """
    dates = validate_grid(series)
    if type(delay) is not int or delay not in (0, 1):
        raise ValueError("unsupported extra daily bars")
    if type(warmup) is not int or warmup < 0:
        raise ValueError("invalid warmup")
    if history_mode is None and not warmup:
        history_mode = "evaluation"
    if type(history_mode) is not str or history_mode not in ("evaluation", "indicator"):
        raise ValueError("explicit evaluation or indicator history required")
    if start is None and end is None and not warmup:
        first, stop = 0, len(dates)
    else:
        first = dates.index(start)
        boundaries = dates + ((datetime.fromisoformat(dates[-1][:-1]) +
                               timedelta(days=1)).isoformat() + "Z",)
        stop = boundaries.index(end)
        if first < warmup or stop <= first:
            raise ValueError("insufficient history or empty window")
        if (warmup if history_mode == "indicator" else 0) + 1 < getattr(signal, "lookback", 1):
            raise ValueError("trend requires earlier closes")
    offset = first if history_mode == "evaluation" else first - warmup
    initial = number(initial_cash, "initial_cash")
    if not initial:
        raise ValueError("positive starting cash required")
    fee = number(fee_bps, "fee_bps", 0, 9999)/10000
    slip = number(slippage_bps, "slippage_bps", 0, 9999)/10000
    cap = number(max_position_weight, "max_position_weight", 0, 1)
    if not cap or not callable(signal):
        raise ValueError("positive cap and callable signal required")
    symbols = tuple(sorted(series))
    # Freeze all price inputs before invoking user callbacks.
    opens = {s: tuple(float(r["open"]) for r in series[s]) for s in symbols}
    closes = {s: tuple(float(r["close"]) for r in series[s]) for s in symbols}
    volumes = {s: tuple(r["volume"] for r in series[s]) for s in symbols}
    qty = dict.fromkeys(symbols, 0.0)
    cash = initial
    ledger, trades = [], []
    queue = {}
    lag = 1 + delay
    for i in range(first, stop):
        date = dates[i]
        pending = queue.pop(i, None)
        turnover = 0.0
        if pending is not None:
            if i == 0:
                raise AssertionError("no prior close")
            cash, batch, open_nav = rebalance(cash, qty, {s: opens[s][i] for s in symbols}, pending, fee, slip)
            if any(not volumes[t["instrument"]][i] for t in batch):
                raise ValueError("zero-volume fill prohibited")
            turnover = fsum(t["notional"] for t in batch)/open_nav
            trades.extend(dict(t, signal_date=dates[i-lag], execution_date=date) for t in batch)
        position_value = fsum(qty[s]*closes[s][i] for s in symbols)
        nav = cash + position_value
        if not isfinite(nav) or nav <= 0:
            raise ArithmeticError("invalid ending equity")
        ledger.append({"date": date, "equity": nav, "cash": cash,
                       "positions": dict(qty), "invested_fraction": position_value/nav,
                       "turnover": turnover})
        if i + lag < stop:
            history = MappingProxyType({s: closes[s][offset:i+1] for s in symbols})
            queue[i + lag] = checked_weights(signal(history), symbols, cap)
    return {"delay": delay, "warmup": warmup,
            "timing": "hypothetical delayed" if delay else "diagnostic zero-latency",
            "research_only": True, "costs_verified": False, "initial_cash": initial,
            "fee_bps": fee_bps, "slippage_bps": slippage_bps,
            "max_position_weight": cap, "ledger": ledger, "trades": trades,
            "metrics": metrics(initial, ledger, trades)}
