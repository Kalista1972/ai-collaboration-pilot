"""Pure source adapters for Meridian Strategy Lab.

Adapters accept already-retrieved JSON-like mappings. They never perform network
access, authentication, filesystem operations or order execution.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .registry import canonical_instrument_id


def _text(value: Any, default: str = "") -> str:
    return value.strip() if isinstance(value, str) else default


def _active(value: Any) -> str:
    status = _text(value).lower()
    if status in {"online", "active", "tradable", "trading", "enabled", "asset_status_active", "trading_status_tradable"}:
        return "active"
    if status in {"disabled", "offline", "inactive", "asset_status_inactive"}:
        return "inactive"
    if status in {"closing_only", "cancel_only"}:
        return "closing_only"
    return "unknown"


def _status(item):
    flags = ("is_disabled", "trading_disabled", "disabled", "cancel_only",
             "limit_only", "post_only", "view_only", "auction_mode")
    if any(item.get(k, False) is not False for k in flags):
        return "inactive"
    states = {_active(item[k]) for k in ("status", "trading_status", "tradability") if k in item}
    if "inactive" in states:
        return "inactive"
    return states.pop() if len(states) == 1 else "unknown"


def _record(
    *,
    venue: str,
    symbol: str,
    underlying: str,
    asset_class: str,
    instrument_type: str,
    quote_currency: str,
    status: str,
    available_from: str,
    source_ref: str,
    liquidity_24h_quote: Any = None,
    trading_hours: str | None = None,
) -> dict[str, Any]:
    symbol = _text(symbol)
    quote_currency = _text(quote_currency).upper()
    return {
        "instrument_id": canonical_instrument_id(venue, symbol, instrument_type, quote_currency),
        "venue": venue,
        "symbol": symbol,
        "underlying": _text(underlying) or symbol.split("-")[0].split("/")[0],
        "asset_class": asset_class,
        "instrument_type": instrument_type,
        "quote_currency": quote_currency,
        "usdc_preferred": quote_currency == "USDC" and asset_class == "crypto",
        "status": status,
        "available_from": available_from,
        "trading_hours": trading_hours,
        "liquidity_24h_quote": liquidity_24h_quote if isinstance(liquidity_24h_quote, (int, float)) else None,
        "source_ref": source_ref,
    }


def _items(payload: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
    for key in ("products", "markets", "assets", "data", "results"):
        value = payload.get(key)
        if isinstance(value, list):
            return (item for item in value if isinstance(item, Mapping))
    return ()


def adapt_coinbase_products(payload: Mapping[str, Any], *, as_of: str) -> list[dict[str, Any]]:
    """Normalise Coinbase Advanced public product records.

    Coinbase product IDs use BASE-QUOTE. Only spot crypto products are retained;
    non-crypto and derivative records are ignored by this v1 adapter.
    """
    output = []
    for item in _items(payload):
        product_id = _text(item.get("product_id") or item.get("id"))
        base = _text(item.get("base_currency_id") or item.get("base_currency"))
        quote = _text(item.get("quote_currency_id") or item.get("quote_currency"))
        if not (base and quote and product_id):
            parts = product_id.split("-")
            if len(parts) == 2:
                base, quote = parts
        if not base or not quote:
            continue
        product_type = _text(item.get("product_type"), "SPOT").upper()
        if product_type not in {"SPOT", "UNKNOWN_PRODUCT_TYPE"}:
            continue
        output.append(_record(
            venue="coinbase",
            symbol=product_id,
            underlying=base,
            asset_class="crypto",
            instrument_type="spot",
            quote_currency=quote,
            status=_status(item),
            available_from=_text(item.get("list_time") or item.get("created_at"), as_of),
            source_ref=product_id,
            liquidity_24h_quote=None,  # unverified units
        ))
    return output


def adapt_revolut_x_markets(payload: Mapping[str, Any], *, as_of: str) -> list[dict[str, Any]]:
    """Normalise public Revolut X market/configuration records."""
    output = []
    for item in _items(payload):
        symbol = _text(item.get("symbol") or item.get("market") or item.get("pair"))
        base = _text(item.get("base_currency") or item.get("base") or item.get("base_currency_code"))
        quote = _text(item.get("quote_currency") or item.get("quote") or item.get("quote_currency_code"))
        if not (symbol and base and quote):
            parts = symbol.replace("/", "-").split("-")
            if len(parts) == 2:
                base, quote = parts
        if not (symbol and base and quote):
            continue
        output.append(_record(
            venue="revolut_x",
            symbol=symbol,
            underlying=base,
            asset_class="crypto",
            instrument_type="spot",
            quote_currency=quote,
            status=_status(item),
            available_from=_text(item.get("created_at") or item.get("list_time"), as_of),
            source_ref=symbol,
            liquidity_24h_quote=item.get("quote_volume"),
        ))
    return output


def adapt_robinhood_assets(payload: Mapping[str, Any], *, as_of: str) -> list[dict[str, Any]]:
    """Normalise Robinhood EU asset records, keeping stock tokens distinct."""
    output = []
    for item in _items(payload):
        symbol = _text(item.get("symbol") or item.get("ticker") or item.get("tokenSymbol") or item.get("id"))
        underlying = _text(item.get("underlying_symbol") or item.get("underlying") or item.get("tokenSymbol") or symbol)
        kind = _text(item.get("asset_type") or item.get("type") or item.get("instrument_type")).lower()
        is_chain_stock_token = bool(item.get("tokenSymbol")) and "token" in _text(item.get("tokenName")).lower()
        if not symbol:
            continue
        if "stock" in kind or "etf" in kind or item.get("stock_token") is True or is_chain_stock_token:
            asset_class = "etf_token" if "etf" in kind else "equity_token"
            instrument_type = "classic_stock_token"
            quote = _text(item.get("currency") or item.get("quote_currency"), "USD")
        else:
            asset_class = "crypto"
            instrument_type = "spot"
            quote = _text(item.get("currency") or item.get("quote_currency"), "USD")
        output.append(_record(
            venue="robinhood_eu",
            symbol=symbol,
            underlying=underlying,
            asset_class=asset_class,
            instrument_type=instrument_type,
            quote_currency=quote,
            status=_status(item),
            available_from=_text(item.get("created_at") or item.get("list_time"), as_of),
            source_ref=_text(item.get("id") or symbol),
            trading_hours=_text(item.get("trading_hours")) or None,
        ))
    return output


def build_snapshot(
    *,
    snapshot_id: str,
    as_of: str,
    source_records: Iterable[Mapping[str, Any]],
    source_completeness: Mapping[str, str],
) -> dict[str, Any]:
    """Build a deterministic EU snapshot and preserve source completeness."""
    instruments = list(source_records)
    return {
        "snapshot_id": snapshot_id,
        "as_of": as_of,
        "jurisdiction": "EU",
        "sources": sorted(source_completeness),
        "source_completeness": dict(sorted(source_completeness.items())),
        "instruments": instruments,
    }

