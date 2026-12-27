"""Synthetic v2 executable schema. Trusted host supplies revision and approval."""
import hashlib
import json
import re
import sys
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path

from . import benchmarks
from .backtest import simulate, validate_grid

A, B = "synthetic:a-test:spot:test", "synthetic:b-test:spot:test"
COSTS = [[0, 0], [10, 5], [25, 10], [50, 25]]


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def require(condition):
    if not condition:
        raise ValueError("synthetic v2 contract mismatch")


def plain(obj):
    # Snapshot ordinary JSON values without accepting callbacks or custom mappings.
    if type(obj) is dict:
        require(all(type(k) is str for k in obj))
        return {k: plain(v) for k, v in obj.items()}
    if type(obj) is list:
        return [plain(v) for v in obj]
    require(type(obj) in (str, int, float, bool, type(None)))
    return obj


def stamp(i):
    return (date(2000, 1, 1) + timedelta(days=i)).isoformat() + "T00:00:00Z"


def fixture():
    def row(i, direction):
        price = 100 + direction * (i % 31)
        return dict(timestamp=stamp(i), open=price, high=price, low=price,
                    close=price, volume=10)
    return {A: [row(i, 1) for i in range(510)],
            B: [row(i, -1) for i in range(2, 512)]}


def common_window(source, instruments):
    """Intersect complete daily sources by exact ID. Return [start, end) and rows."""
    if not isinstance(source, Mapping):
        raise ValueError("instrument mapping required")
    source = plain(dict(source))
    if (not source
            or not isinstance(instruments, (list, tuple, set, frozenset))
            or any(type(s) is not str or not s.strip() for s in instruments)
            or len(instruments) != len(source) or set(instruments) != set(source)):
        raise ValueError("exact nonempty instrument set required")
    grids = {s: validate_grid({s: rows}) for s, rows in source.items()}
    first = max(g[0] for g in grids.values())
    last = min(g[-1] for g in grids.values())
    if first > last:
        raise ValueError("empty common window")
    series = {s: [r for r in rows if first <= r["timestamp"] <= last]
              for s, rows in source.items()}
    grid = validate_grid(series)
    require(grid[0] == first and grid[-1] == last)
    end = (date.fromisoformat(last[:10]) + timedelta(days=1)).isoformat() + "T00:00:00Z"
    manifest = dict(kind="daily-intersection", instruments=sorted(source),
                    interval="1d", timezone="UTC", start=first, end=end,
                    coverage="pass", source_sha256={s: digest(source[s]) for s in source},
                    series_sha256={s: digest(series[s]) for s in series})
    return manifest, series


def synthetic_window():
    manifest, rows = common_window(fixture(), [A, B])
    return dict(manifest, kind="generated-v2", quote="TEST"), rows


def benchmark(name):
    reviewed = {"cash": benchmarks.cash, "hold-a": benchmarks.buy_and_hold(A),
                "equal-hold": benchmarks.equal_weight(),
                "equal-30": benchmarks.equal_weight(30),
                "equal-daily": benchmarks.equal_weight(1),
                "trend-100": benchmarks.simple_trend(100)}
    require(type(name) is str and name in reviewed)
    return reviewed[name]


def freeze(manifest, strategy, cost, delay, segments, revision):
    """Build the only accepted experiment shape. No approval issued here."""
    require(type(revision) is str and re.fullmatch("[0-9a-f]{40}", revision))
    benchmark(strategy)
    require(canonical(cost) in [canonical(c) for c in COSTS])
    require(type(delay) is int and delay in (0, 1))
    require(type(segments) is list and 1 <= len(segments) <= 2)
    boundaries = [stamp(i) for i in range(2, 511)]
    previous = 0
    for segment, name in zip(segments, ("development", "validation")):
        require(type(segment) is dict and set(segment) == {"name", "start", "end"})
        require(segment["name"] == name)
        left, right = (boundaries.index(segment[k]) for k in ("start", "end"))
        require(left >= max(previous, 99) and right - left >= 2 + delay)
        previous = right
    fields = dict(manifest=manifest, strategy=strategy, cost=cost, delay=delay,
                  warmup=99, segments=segments, initial_cash=100,
                  metrics="daily-365-v2", policy="research-only-no-promotion")
    hashes = {k: digest(v) for k, v in fields.items()}
    for module in ("__init__.py", "benchmarks.py", "backtest.py", "data.py", "runner.py"):
        hashes[module] = hashlib.sha256(Path(__file__).with_name(module).read_bytes()).hexdigest()
    return plain(dict(schema="synthetic-v2", revision=revision, hashes=hashes, **fields))


def run(experiment, series, *, revision, scope, approval=None):
    e, rows, record = map(plain, (experiment, series, approval))
    require(type(e) is dict and type(scope) is str)
    manifest, expected = synthetic_window()
    require(canonical(rows) == canonical(expected))
    frozen = freeze(manifest, e.get("strategy"), e.get("cost"), e.get("delay"),
                    e.get("segments"), revision)
    require(canonical(e) == canonical(frozen))
    segments = {s["name"]: s for s in e["segments"]}
    require(scope in segments)
    segment = segments[scope]
    binding = dict(scope=scope, revision=revision, experiment_sha256=digest(e),
                   manifest_sha256=digest(manifest), series_sha256=manifest["series_sha256"])
    require(canonical(record) == canonical(dict(binding, synthetic_only=True)))
    fee, slip = e["cost"]
    mode = "indicator" if e["strategy"] == "trend-100" else "evaluation"
    result = simulate(rows, benchmark(e["strategy"]), initial_cash=e["initial_cash"],
                      fee_bps=fee, slippage_bps=slip, delay=e["delay"], warmup=e["warmup"],
                      history_mode=mode, start=segment["start"], end=segment["end"])
    envelope = dict(binding, hashes=e["hashes"], segment=segment, strategy=e["strategy"],
                    runtime=dict(implementation=sys.implementation.name, version=sys.version),
                    execution_model=dict(history_mode=mode, interval="1d",
                                         signal="close", fill="open", lag_bars=1 + e["delay"]),
                    research_only=True, costs_verified=False, cost=e["cost"],
                    cost_label="hypothetical" if fee else "diagnostic zero-cost",
                    blockers=["synthetic only", "eligibility", "costs", "independent review"],
                    result=result)
    return canonical(dict(envelope, result_sha256=digest(envelope)))
