# Meridian Strategy Lab v1

This directory contains the foundation for a reproducible research lab for crypto spot and tokenised-equity research.

## Scope

- Build dated, auditable asset-universe snapshots.
- Prefer USDC quote pairs for crypto spot; record fiat fallbacks explicitly.
- Keep Robinhood Classic Stock Tokens separate from underlying shares.
- Freeze data and experiment manifests before analysis.
- Require independent replication and robustness checks before paper-trading consideration.

This foundation does not place orders, use credentials, modify repository settings, merge branches, or authorise live trading.

## Components

- `schemas/universe.schema.json`: instrument and venue snapshot records.
- `schemas/experiment.schema.json`: legacy proposal only.
- `schemas/report.schema.json`: standard experiment result report.
- `registry.py`: deterministic validation and quote-selection helpers.
- `adapters.py`: pure Coinbase, Revolut X and Robinhood inventory adapters.
- `snapshots/`: dated inventories or explicitly incomplete source manifests.
- `tests/test_registry.py`: foundation tests.

## Research stages

research candidate -> reproducible backtest -> independent replication -> robustness candidate -> paper-trading candidate -> separately approved live-capital decision.

The default verdict is reject unless the predeclared tests are passed.

## Daily candle ingestion

From repository root, run `python3 -m strategy_lab.collect_daily strategy_lab/manifests/crypto_daily_v1.json /path/to/new-local-snapshot.json`. This makes public Coinbase GET requests only. The output must not already exist. Exit 2 means the frozen data gate is blocked; do not use that snapshot for approved backtesting. Run offline tests with `python3 -I -B -m unittest discover -s strategy_lab/tests -v`.

- `data.py`: strict daily candle and manifest validation.
- `ingest.py`: paginated public historical data collection, coverage checks and content hashes.
- `collect_daily.py`: explicit collection CLI.
- `evidence/crypto_daily_2026-12-27_coverage.json`: first observed retrieval and its coverage audit (no market price series).

The first retrieval found complete BTC-USDC and ETH-USDC coverage but 167 missing leading SOL-USDC days. The original frozen manifest is unchanged and **blocked**. A candidate common window starts 2021-06-17, subject to a separate manifest and review; no missing data is fabricated. A public product feed is not proof of account entitlement or distinct USDC liquidity. Trading costs remain unverified. No strategy has yet been evaluated.

## Portfolio simulation v1

- `backtest.py`: offline next-open spot simulator, post-cost target weights, daily NAV and metrics.
- `benchmarks.py`: cash, buy-and-hold, equal-weight buy-and-hold, periodic rebalance, trend sleeves.
- `tests/test_backtest.py`: 13 synthetic cases, including no-look-ahead, cash and round-trip costs.
- `manifests/crypto_daily_common_window_candidate_v1.json`: separate coverage-based common-window candidate.
- `evidence/common_window_candidate_coverage.json`: reported parent snapshot and filtered data hashes.
- `BACKTEST_PROTOCOL.md`: proposed baselines, date splits, hypothetical costs, limitations and review gates.

## Synthetic corrections

Use `runner.py` for the generated two-instrument fixture only. Its executable
synthetic-v2 schema supersedes the permissive legacy experiment and report
proposals for these tests. No external schema package is required. Review
[controls and limitations](evidence/CORRECT-01.md) and the revised protocol.
The original gate remains BLOCKED and the candidate remains unapproved.
The historical collection CLI above is outside the offline test workflow.
