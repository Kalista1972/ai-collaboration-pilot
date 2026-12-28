"""Read-only Coinbase daily candle collection for a frozen manifest.

The manifest interval is [start, end) in UTC. No substitution of USD for
USDC, interpolation, or silent deduplication is allowed. All data is
unapproved for execution; this module establishes coverage only.
"""
from __future__ import annotations

import hashlib
from http.client import HTTPException
import json
import math
import re
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .data import validate_candle, validate_data_manifest

DAY = 86400
BATCH_DAYS = 300
SOURCE = "coinbase_advanced_historical_candles"
BASE = "https://api.coinbase.com/api/v3/brokerage/market/products"


def canonical_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def utc(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def epoch(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None or parsed.utcoffset().total_seconds() != 0:
        raise ValueError("UTC required")
    if parsed.microsecond:
        raise ValueError("whole seconds required")
    return int(parsed.timestamp())


def product_id(instrument):
    match = re.fullmatch(r"coinbase:([a-z0-9]+)-([a-z0-9]+):spot:([a-z0-9]+)", instrument)
    if not match or match[2] != match[3]:
        raise ValueError("unsupported or inconsistent Coinbase spot instrument")
    return f"{match[1]}-{match[2]}".upper()


def windows(start, end):
    if start >= end or start % DAY or end % DAY:
        raise ValueError("daily range must use UTC midnight boundaries")
    for left in range(start, end, BATCH_DAYS * DAY):
        yield left, min(left + BATCH_DAYS * DAY, end)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_public(product, start, end):
    """Only GET, no authorization, no redirects, one bounded response."""
    if not re.fullmatch(r"[A-Z0-9]+-[A-Z0-9]+", product):
        raise ValueError("invalid product")
    query = urlencode({"start": start, "end": end - 1, "granularity": "ONE_DAY", "limit": BATCH_DAYS + 1})
    request = Request(f"{BASE}/{product}/candles?{query}", headers={"Accept": "application/json", "User-Agent": "Meridian-Strategy-Lab/1.0", "Cache-Control": "no-cache"}, method="GET")
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("oversized response")
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def normalize(row):
    if not isinstance(row, dict) or type(row.get("start")) is not str or not re.fullmatch(r"[0-9]+", row["start"]):
        raise ValueError("invalid provider candle timestamp")
    timestamp = int(row["start"])
    if timestamp % DAY:
        raise ValueError("misaligned daily candle")
    candle = {"timestamp": utc(timestamp)}
    for key in ("open", "high", "low", "close", "volume"):
        value = row.get(key)
        if type(value) not in (int, float, str):
            raise ValueError("invalid numeric field")
        try:
            number = float(value)
        except (ValueError, OverflowError) as exc:
            raise ValueError("invalid numeric field") from exc
        if not math.isfinite(number) or (key != "volume" and number <= 0):
            raise ValueError("nonfinite or nonpositive price")
        candle[key] = number
    validate_candle(candle)
    return timestamp, candle


def collect(manifest, fetched_at, fetch=fetch_public):
    validate_data_manifest(manifest)
    if manifest["bar_interval"] != "1d" or manifest["sources"] != [SOURCE] or manifest["missing_data_policy"] != "fail":
        raise ValueError("only the strict daily Coinbase manifest is supported")
    start, end = epoch(manifest["start"]), epoch(manifest["end"])
    if end > epoch(fetched_at):
        raise ValueError("manifest includes unfinished future bars")
    slices = list(windows(start, end))
    products = [(i, product_id(i)) for i in manifest["instruments"]]
    series, coverage = {}, {}
    for instrument, product in products:
        rows, errors, requests, duplicates = {}, [], [], 0
        for left, right in slices:
            try:
                payload, raw_hash = fetch(product, left, right)
                if not isinstance(payload, dict) or not isinstance(payload.get("candles"), list):
                    raise ValueError("missing candles array")
                requests.append({"start": utc(left), "end_exclusive": utc(right), "raw_sha256": raw_hash, "returned": len(payload["candles"])})
                for row in payload["candles"]:
                    timestamp, candle = normalize(row)
                    if not left <= timestamp < right:
                        raise ValueError("out-of-window candle")
                    if timestamp in rows:
                        duplicates += 1
                        if rows[timestamp] != candle:
                            raise ValueError("conflicting duplicate candle")
                    else:
                        rows[timestamp] = candle
            except (HTTPException, OSError, ValueError, OverflowError, TypeError) as exc:
                errors.append({"start": utc(left), "end_exclusive": utc(right), "error": str(exc)})
                # Do not keep requesting a denied or failing endpoint.
                break
        missing = [utc(t) for t in range(start, end, DAY) if t not in rows]
        candles = [rows[t] for t in sorted(rows)]
        series[instrument] = candles
        coverage[instrument] = {
            "expected": (end - start) // DAY, "observed": len(candles),
            "first": candles[0]["timestamp"] if candles else None,
            "last": candles[-1]["timestamp"] if candles else None,
            "missing": missing, "duplicates": duplicates, "errors": errors,
            "requests": requests, "normalized_sha256": digest(candles),
            "status": "pass" if not (missing or duplicates or errors) else "blocked",
        }
    return {"manifest_id": manifest["manifest_id"], "manifest_sha256": digest(manifest),
            "retrieval_started_at": fetched_at, "source": SOURCE, "coverage": coverage,
            "data_status": "pass" if all(c["status"] == "pass" for c in coverage.values()) else "blocked",
            "backtest_approved": False, "series": series}
