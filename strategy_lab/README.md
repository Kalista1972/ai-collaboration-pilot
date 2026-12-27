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
