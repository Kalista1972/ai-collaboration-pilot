"""Deterministic contracts for historical market-data manifests and candles.

This module deliberately does not fetch data.  Providers are handled outside the
research kernel; these helpers validate the frozen inputs that a run is allowed
to consume.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
import math
from typing import Any


REQUIRED_CANDLE_FIELDS = ("timestamp", "open", "high", "low", "close", "volume")


def _is_number(value: Any) -> bool:
    return type(value) in (int, float) and abs(value) <= 1e100 and math.isfinite(value)


def validate_candle(candle: Mapping[str, Any]) -> None:
    """Validate one UTC OHLCV candle without coercing provider data."""
    missing = [field for field in REQUIRED_CANDLE_FIELDS if field not in candle]
    if missing:
        raise ValueError(f"candle missing fields: {','.join(missing)}")
    timestamp = candle["timestamp"]
    if not isinstance(timestamp, str) or not timestamp.endswith("Z"):
        raise ValueError("candle timestamp must be an ISO-8601 UTC string ending in Z")
    try:
        datetime.fromisoformat(timestamp[:-1] + "+00:00")
    except ValueError as exc:
        raise ValueError("candle timestamp is not valid ISO-8601") from exc
    values = [candle[field] for field in ("open", "high", "low", "close", "volume")]
    if not all(_is_number(value) and value >= 0 for value in values):
        raise ValueError("OHLCV values must be finite non-negative numbers up to 1e100")
    if candle["high"] < max(candle["open"], candle["close"]) or candle["low"] > min(candle["open"], candle["close"]):
        raise ValueError("candle high/low do not contain open and close")


def validate_data_manifest(manifest: Mapping[str, Any]) -> None:
    """Validate the immutable inputs and policies for a historical-data run."""
    required = ("manifest_id", "created_at", "universe_snapshot_id", "instruments", "bar_interval", "start", "end", "sources", "required_fields", "missing_data_policy", "fee_model")
    if set(manifest) - set(required) - {"timezone", "notes", "adjustments"}:
        raise ValueError("unknown manifest fields")
    if manifest.get("timezone", "UTC") != "UTC":
        raise ValueError("UTC required")
    missing = [field for field in required if field not in manifest]
    if missing:
        raise ValueError(f"manifest missing fields: {','.join(missing)}")
    if not isinstance(manifest["instruments"], list) or not manifest["instruments"]:
        raise ValueError("manifest instruments must be a non-empty list")
    if len(set(manifest["instruments"])) != len(manifest["instruments"]):
        raise ValueError("manifest instruments must be unique")
    if manifest["bar_interval"] not in {"1m", "5m", "15m", "1h", "4h", "1d"}:
        raise ValueError("unsupported bar interval")
    for field in ("created_at", "start", "end"):
        value = manifest[field]
        if not isinstance(value, str) or not value.endswith("Z"):
            raise ValueError(f"{field} must be an ISO-8601 UTC string ending in Z")
        try:
            parsed = datetime.fromisoformat(value[:-1] + "+00:00")
            if field != "created_at" and manifest["bar_interval"] == "1d":
                if value != parsed.date().isoformat() + "T00:00:00Z":
                    raise ValueError("UTC midnight required")
        except ValueError as exc:
            raise ValueError(f"{field} is not valid ISO-8601") from exc
    if datetime.fromisoformat(manifest["start"][:-1] + "+00:00") >= datetime.fromisoformat(manifest["end"][:-1] + "+00:00"):
        raise ValueError("manifest start must precede end")
    if not isinstance(manifest["sources"], list) or not manifest["sources"]:
        raise ValueError("manifest sources must be a non-empty list")
    if not isinstance(manifest["required_fields"], list) or set(REQUIRED_CANDLE_FIELDS) - set(manifest["required_fields"]):
        raise ValueError("required_fields must include the complete OHLCV contract")
    if manifest["missing_data_policy"] not in {"fail", "explicit_gap", "drop_incomplete_bar"}:
        raise ValueError("unsupported missing-data policy")
    if not isinstance(manifest["fee_model"], Mapping):
        raise ValueError("fee_model must be an object")


def candle_key(instrument_id: str, candle: Mapping[str, Any]) -> tuple[str, str]:
    """Return a stable deduplication key for a validated candle."""
    validate_candle(candle)
    return instrument_id, candle["timestamp"]

