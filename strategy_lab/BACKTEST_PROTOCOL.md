# Backtest engine v1 — proposed research protocol

Status: engineering / review candidate. No real-data performance run yet.
The original frozen data manifest remains blocked. The separate common-window
candidate has a complete grid of 2,019 days for each of the three instruments
from 2021-06-17 to 2026-12-26 inclusive; eligibility, cost and independent
review gates remain unresolved. Do not treat data completeness as approval.

## Simulation contract

- Daily UTC bars; identical contiguous grid, no extrapolation or forward-fill.
- Start in cash, first close generates a signal for the next open. Signal
  receives only immutable close-price histories available through that close.
- Long-only spot; no leverage, short sales, borrowing, funding or yield.
- Target weights are solved against post-cost open NAV; sells before buys,
  idle capital stays in cash, fees charged on execution notional, slippage on
  both sides of the open. Position cap applies to requested target weights,
  not intraday or between-rebalance drift.
- Mark positions at daily close. No terminal liquidation; final positions
  retain unrealised P&L. Initial capital is included in drawdown and returns.
- Turnover is gross buy plus sell open notional divided by pre-trade NAV,
  summed over sessions. Recovery days are complete peak-to-recovery durations;
  ongoing underwater duration is reported separately. Intraday drawdown is
  not measured.
- Annualisation uses 365 daily observations, zero risk-free/target rates,
  sample return volatility for Sharpe, downside RMS for Sortino; undefined
  ratios are null. USDC is the accounting numeraire, not assumed EUR/USD
  equivalent or risk-free. No FX, tax, platform interruption, lot/tick size,
  minimum order, partial fill, liquidity/market impact or depeg model yet.
- This is a pure simulation kernel, not an authorisation boundary. Signal
  modules must be trusted, inspected and reviewed; a malicious callback can
  access ambient Python state. Real-data runners must separately enforce input
  hashes, approval state and experiment freeze before calling the kernel.

## Baselines to freeze before first results

1. Cash (zero yield).
2. BTC buy and hold.
3. Equal weight BTC/ETH/SOL, initial allocation and no rebalance.
4. Equal weight BTC/ETH/SOL, rebalance every 30 calendar days from first signal.
5. Equal fixed sleeves: active only if previous close is above its trailing
   100-day simple moving average; inactive sleeve remains cash; no redistribution.

All baselines use identical starting notional and accounting. Treat initial
cash and 100-day warm-up as part of measured time, not omitted observations.
Suggested sensitivity scenarios in per-side bps (fee/slippage): 0/0 diagnostic,
10/5, 25/10 and 50/25. These are hypothetical, not verified venue costs.
Zero-cost performance cannot support promotion. Real cost evidence and account
eligibility remain prerequisites.

## Proposed research split (UTC, end-exclusive)

- Development: 2021-06-17 to 2024-01-01.
- Validation: 2024-01-01 to 2025-01-01.
- Holdout: 2025-01-01 to 2026-12-27.

These dates were proposed before performance analysis. No holdout tuning.
At each standalone evaluation, restart in cash; the v1 kernel does not yet
support pre-window warm-up. Segment reporting, regime definitions, portfolio
blend optimisation, experiment manifests and multi-run evidence/report
integration remain future work. Freeze these rules before any performance run.

## Independent review

Inspect data-grid and timing, target accounting and cost algebra, metrics,
synthetic tests, manifest linkage and the no-look-ahead prefix test. Challenge
assumptions and propose missing cases. Python 3.12.16 used in interactive
development. This is not a Claude review or final sign-off.
