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

## Frozen proposed dates

All intervals use UTC midnight and exclude the end. Coverage and the
99-close requirement alone determine the dates. No price outcomes or
parameter selection informed this split.

| Purpose | Start | End | Days |
|---|---|---|---|
| Signal history only | 2021-06-17 | 2021-09-24 | 99 |
| Development | 2021-09-24 | 2024-01-01 | 829 |
| Validation | 2024-01-01 | 2025-01-01 | 366 |

Validation restarts from cash. Its preceding 99 closes serve only as
indicator history. Keep 2025–26 quarantined with no access. All historical
periods are retrospective, with human hindsight and possible model training
exposure. None is a clean holdout. Coverage and inference are conditional on
selected survivors BTC/ETH/SOL. First candles do not prove listing history.
Reserve separately authorised prospective observations strictly after actual
experiment freeze, without tuning on them. Predeclare limits and report
every attempt including failures.

## Synthetic execution and remaining limits

Pass explicit history_mode with any positive warm-up. In evaluation mode
the history starts at the first evaluation close, including for wrapped hold
and periodic callbacks. Indicator mode prepends exactly the requested prior
closes. With zero warm-up the default is evaluation. The runner selects
indicator for trend-100 and evaluation for every other reviewed benchmark.
The envelope labels the implementation, full Python version and daily
close-to-open model. Expect byte-identical replay with identical inputs,
source and pinned runtime only. Cross-version bytes may differ.

runner.common_window(source, instruments) takes supplied daily OHLCV lists
keyed by exact IDs. It validates even discarded tails and returns a UTC
[start, end) intersection with SHA-256 per original and filtered list over
compact sorted-key JSON. It neither infers quotes nor grants execution.
Only regenerated synthetic TEST rows pass the runner. Caller-supplied
revision and scoped record check consistency only. Module hashes describe
disk files and cannot attest loaded code. There is no sandbox, external
approval ledger, split storage or one-use grant. See the historical
[correction evidence](evidence/CORRECT-01.md). Six legacy snapshot records
marked delisted fall outside current validation. Preserve the snapshot
and require a reviewed replacement before relying on it.

Full-day zero volume is known after the open. Treat refusal as a post-run
data-quality stop and retain aborted attempts in any future access log.
French account entitlement, distinct USDC book, fee tiers, spread and depth
remain unresolved. The original gate stays blocked and the candidate stays
unapproved. Technical completion grants no market-data access or research.
