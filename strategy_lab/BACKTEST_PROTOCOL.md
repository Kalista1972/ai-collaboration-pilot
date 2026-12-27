# Backtest engine v1 — proposed research protocol

Status: engineering / review candidate. No real-data performance run yet.
The original frozen data manifest remains blocked. The separate common-window
candidate has a complete grid of 2,019 days for each of the three instruments
from 2021-06-17 to 2026-12-26 inclusive; eligibility, cost and independent
review gates remain unresolved. Do not treat data completeness as approval.

## Simulation contract

- Daily UTC bars; identical contiguous grid, no extrapolation or forward-fill.
- Evaluate UTC [start,end) from cash. The first evaluation close produces the
  first target. Trend uses 99 contiguous prior closes plus that close. No warm-up
  trades, positions, fees, returns or metrics. Explicit windows refuse missing
  required history. Legacy whole-series cold starts are diagnostic only.
- At close i queue targets for open i+1 (zero-latency diagnostic on contiguous
  bars) or i+2 (hypothetical one-full-bar delay). Process in order. Skip signals
  whose fills fall outside the window. No intraday execution inference. Refuse
  any fill on zero volume. Positive volume does not establish fill capacity.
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
5. Daily equal weight, to match the trend rebalance cadence.
6. Daily trend resets each active sleeve to 1/N of post-cost total NAV when
   the signal close strictly exceeds its trailing 100-close mean. Leave inactive
   fractions in cash. Compare exposure alongside returns.

All begin with equal cash and timing. Periodic signals use evaluation closes
1, 31, 61 and so on regardless of prior history. These are research benchmarks.
Annualised return, sample volatility, Sharpe and Sortino are null below 365
daily observations. Downside RMS includes zeros on nonnegative days.
Undefined or overflowing annual statistics are null. Unsupported numeric
ranges fail validation. No parameter search on market outcomes.
Suggested sensitivity scenarios in per-side bps (fee/slippage): 0/0 diagnostic,
10/5, 25/10 and 50/25. These are hypothetical, not verified venue costs.
Zero-cost performance cannot support promotion. Real cost evidence and account
eligibility remain prerequisites.

## Proposed research split (UTC, end-exclusive)

- Development: 2021-06-17 to 2024-01-01.
- Validation: 2024-01-01 to 2025-01-01.
- Retrospective secondary check only, 2025-01-01 to 2026-12-27.

These historical ranges convey no grants. The proposed development start lacks
99 earlier common bars. A future freeze would need a later evaluation start or
separately verified history. Model training and human hindsight contaminate
the retrospective period. BTC/ETH/SOL are selected survivors. The common start
reflects coverage conditional on that selection. Neither a first candle nor a
retrieval timestamp establishes listing or account eligibility. Inference is
conditional on these assets. Reserve separately authorised prospective evidence
strictly after actual experiment freeze, with no tuning on that evidence.
Predeclare search limits and report all attempts, including rejections.

See [correction evidence](evidence/CORRECT-01.md) for executable synthetic
constraints and outstanding review. No historical or prospective evaluation.
