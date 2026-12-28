"""MSL-HIST-01 private computation kernel. Historical execution disabled."""
import hashlib
import json
import sys
from pathlib import Path

from . import benchmarks
from .backtest import simulate, validate_grid
from .data import REQUIRED_CANDLE_FIELDS
from .runner import canonical, digest

ASSETS = tuple(f"coinbase:{base}-usdc:spot:usdc" for base in ("btc", "eth", "sol"))
SOURCE = "coinbase_advanced_historical_candles"
WINDOWS = {
    "DEV": ("2021-06-17", "2021-09-24", "2024-01-01", 928),
    "VAL": ("2023-09-24", "2024-01-01", "2025-01-01", 465),
}
COSTS = ((0, 0), (10, 5), (25, 10), (50, 25))
LIMITS = ("Retrospective selected survivors. Listing history, provenance, distinct "
          "USDC book, French eligibility, fee tier, depth and spread unresolved. "
          "No FX, tax, depeg, lot size, impact, cash yield or terminal liquidation.")


def launch(*args, **kwargs):
    """Refuse before inspecting any request, package or purported grant."""
    raise PermissionError("historical execution disabled")


def _require(ok):
    if not ok:
        raise ValueError("historical contract mismatch")


def _plan(scope):
    _require(type(scope) is str and scope in WINDOWS)
    for b in range(6):
        for delay in range(2):
            for k, (fee, slip) in enumerate(COSTS):
                yield dict(id=f"MSL-HIST-01/{scope}/B{b:02}/D{delay}/K{k}",
                           history_mode="indicator" if b == 5 else "evaluation",
                           lookback=100 if b == 5 else 1, delay=delay,
                           fee_bps=fee, slippage_bps=slip, initial_cash=10000,
                           cost_label="diagnostic" if not k else "hypothetical")


IDS = tuple(cell["id"] for scope in WINDOWS for cell in _plan(scope))


def _runtime():
    names = ("__init__.py", "historical_runner.py", "runner.py",
             "benchmarks.py", "backtest.py", "data.py")
    return dict(python=sys.version, implementation=sys.implementation.name,
                executable=hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest(),
                platform=sys.platform, modules={
                    name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                    for name in names})


def _decode(raw):
    _require(type(raw) is bytes)
    obj = json.loads(raw)
    _require(type(obj) is dict and canonical(obj) == raw)
    return obj


def _check(scope, package, frozen):
    """Compare canonical package bytes with a separate record. No authentication."""
    _require(type(scope) is str and scope in WINDOWS)
    obj = _decode(package)
    _require(set(obj) == {"scope", "source", "origin", "series"})
    _require(obj["scope"] == scope and obj["source"] == SOURCE)
    _require(type(obj["origin"]) is str and len(obj["origin"]) == 64
             and set(obj["origin"]) <= set("0123456789abcdef"))
    series = obj["series"]
    _require(type(series) is dict and set(series) == set(ASSETS))
    first, start, end, size = WINDOWS[scope]
    for rows in series.values():
        _require(type(rows) is list and len(rows) == size)
        for row in rows:
            _require(type(row) is dict and row.keys() == set(REQUIRED_CANDLE_FIELDS))
    dates = validate_grid(series)
    _require(dates[0] == first + "T00:00:00Z" and dates[99] == start + "T00:00:00Z")
    record = dict(scope=scope, source=SOURCE, origin=obj["origin"],
                  package_sha256=digest(obj),
                  series_sha256={s: digest(series[s]) for s in ASSETS},
                  window=WINDOWS[scope], warmup=99,
                  cells=list(_plan(scope)))
    _require(type(frozen) is bytes and canonical(record) == frozen)
    return series, record


def _compute(scope, package, frozen, attempt, *, release=None):
    """Internal one-cell primitive for isolated fixture tests. No paths or signals."""
    _require(type(scope) is str and scope in WINDOWS)
    _require(type(attempt) is str and attempt in IDS)
    cell = next((c for c in _plan(scope) if c["id"] == attempt), None)
    _require(cell is not None)
    if release is not None:
        _require(release["runtime"] == _runtime())
    series, record = _check(scope, package, frozen)
    strategy = attempt.split("/")[2]
    signal = {
        "B00": benchmarks.cash,
        "B01": benchmarks.buy_and_hold(ASSETS[0]),
        "B02": benchmarks.equal_weight(),
        "B03": benchmarks.equal_weight(30),
        "B04": benchmarks.equal_weight(1),
        "B05": benchmarks.simple_trend(100),
    }[strategy]
    _, start, end, _ = WINDOWS[scope]
    result = simulate(series, signal, initial_cash=cell["initial_cash"],
                      fee_bps=cell["fee_bps"], slippage_bps=cell["slippage_bps"],
                      delay=cell["delay"], history_mode=cell["history_mode"],
                      warmup=99, start=start + "T00:00:00Z", end=end + "T00:00:00Z")
    result["metrics"]["ending_nav"] = result["ledger"][-1]["equity"]
    if release is not None:
        _require(release["runtime"] == _runtime())
    return _artifact(record, attempt, result, release)


def _artifact(record, attempt, result, release=None):
    cell = next(c for c in record["cells"] if c["id"] == attempt)
    checksum = digest(result)
    envelope = dict(record=record, attempt=attempt, currency="USDC",
                    result_sha256=checksum, limitations=LIMITS,
                    mark="daily close", lag=1 + cell["delay"])
    if release is not None:
        envelope["release"] = release
    return dict(envelope=envelope, envelope_sha256=digest(envelope),
                result=result, result_sha256=checksum)


def verify(scope, package, frozen, attempt, raw, release=None):
    """Check against the host reservation, never an ID supplied by the output."""
    _, record = _check(scope, package, frozen)
    _require(type(attempt) is str and attempt in [c["id"] for c in record["cells"]])
    output = _decode(raw)
    result = output.get("result")
    _require(type(result) is dict and "metrics" in result and "ledger" in result)
    _require(raw == canonical(_artifact(record, attempt, result, release)))
    return digest(output)


if __name__ == "__main__":
    launch()
