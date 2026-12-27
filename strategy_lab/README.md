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
- `schemas/experiment.schema.json`: frozen research experiment manifest.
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
