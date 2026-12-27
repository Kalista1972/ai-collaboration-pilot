"""Deterministic foundation helpers for Meridian Strategy Lab.

This module contains policy logic only. It performs no network access,
filesystem access, credential handling or order execution.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any



def canonical_instrument_id(
    venue: str,
    symbol: str,
    instrument_type: str,
    quote_currency: str,
) -> str:
    """Return a stable, venue-specific identity for an instrument."""
    fields = (venue, symbol, instrument_type, quote_currency)
    if any(not isinstance(value, str) or not value.strip() for value in fields):
        raise ValueError("identity fields must be non-empty strings")
    return ":".join(value.strip().lower().replace("/", "-") for value in fields)


def validate_instrument(record: Mapping[str, Any]) -> None:
    """Validate the policy-critical fields of one registry record."""
    required = (
        "instrument_id", "venue", "symbol", "asset_class",
        "instrument_type", "quote_currency", "status", "available_from",
    )
    if not isinstance(record, Mapping):
        raise ValueError("instrument must be a mapping")
    missing = [key for key in required if key not in record]
    if missing:
        raise ValueError(f"missing required fields: {', '.join(missing)}")
    if record["status"] not in ("active", "inactive", "closing_only", "unknown"):
        raise ValueError("unsupported status")
    if record["instrument_type"] not in {"spot", "classic_stock_token"}:
        raise ValueError("unsupported instrument type")
    if record["asset_class"] not in {"crypto", "equity_token", "etf_token"}:
        raise ValueError("unsupported asset class")
    if record["instrument_type"] == "spot" and record["asset_class"] == "crypto" and record["venue"] not in {"revolut_x", "coinbase", "robinhood_eu"}:
        raise ValueError("unsupported crypto venue")
    if record["instrument_type"] == "classic_stock_token" and (record["venue"] != "robinhood_eu" or record["asset_class"] not in {"equity_token", "etf_token"}):
        raise ValueError("classic stock tokens are restricted to robinhood_eu equity or ETF tokens")
    for key in ("instrument_id", "venue", "symbol", "asset_class",
                "instrument_type", "quote_currency", "status", "available_from"):
        if not isinstance(record[key], str) or not record[key].strip():
            raise ValueError(f"{key} must be a non-empty string")


def choose_crypto_pair(records: Iterable[Mapping[str, Any]], underlying: str) -> Mapping[str, Any] | None:
    """Choose the preferred active spot pair for an underlying.

    USDC is preferred. If multiple active USDC records remain, the record with
    the greatest declared 24-hour quote liquidity wins. Fiat fallbacks are
    considered only when no active USDC record exists.
    """
    candidates = []
    for record in records:
        validate_instrument(record)
        if (
            isinstance(record.get("underlying"), str)
            and isinstance(underlying, str)
            and record.get("underlying", "").upper() == underlying.upper()
            and record.get("asset_class") == "crypto"
            and record.get("instrument_type") == "spot"
            and record.get("status") == "active"
        ):
            candidates.append(record)
    if not candidates:
        return None

    usdc = [record for record in candidates if record["quote_currency"].upper() == "USDC"]
    pool = usdc if usdc else candidates

    def liquidity(record: Mapping[str, Any]) -> float:
        value = record.get("liquidity_24h_quote")
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else -1.0

    return max(pool, key=liquidity)


def validate_snapshot(snapshot: Mapping[str, Any]) -> None:
    """Validate policy-critical snapshot properties without external dependencies."""
    if not isinstance(snapshot, Mapping):
        raise ValueError("snapshot must be a mapping")
    if snapshot.get("jurisdiction") != "EU":
        raise ValueError("snapshot jurisdiction must be EU")
    instruments = snapshot.get("instruments")
    if not isinstance(instruments, list):
        raise ValueError("snapshot instruments must be a list")
    seen: set[str] = set()
    for record in instruments:
        validate_instrument(record)
        identity = record["instrument_id"]
        if identity in seen:
            raise ValueError(f"duplicate instrument_id: {identity}")
        seen.add(identity)
