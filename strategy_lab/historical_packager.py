"""Private host preparation only. No acquisition, persistence or execution."""
import hashlib

from . import historical_runner as h
from .runner import canonical, digest


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _lineage(raw, original, candidate):
    # Collector writes one trailing LF. Manifest pins cover exact reviewed files.
    import json
    check = h._require
    check(_sha(original) == "918fbc00f96f8bf9895fce24c592f12b85393642c8bde79d635d53390956cde7")
    check(_sha(candidate) == "62cbd93c5939b5262a654765a987fa43f3229f01f896f6e683945c7a7f270e89")
    old, new = json.loads(original), json.loads(candidate)
    check(raw.endswith(b"\n"))
    snap = h._decode(raw[:-1])
    check(set(snap) == set("manifest_id manifest_sha256 source series coverage data_status "
                           "backtest_approved retrieval_started_at retrieval_finished_at".split()))
    check(snap["source"] == h.SOURCE and snap["manifest_id"] == old["manifest_id"]
          and snap["manifest_sha256"] == digest(old) and snap["data_status"] == "blocked"
          and snap["backtest_approved"] is False)
    check(set(snap["series"]) == set(snap["coverage"]) == set(h.ASSETS))
    selected = {}
    source_hashes = {}
    for symbol, rows in snap["series"].items():
        first = new["start"] if symbol == h.ASSETS[2] else old["start"]
        check(type(rows) is list)
        for row in rows:
            check(set(row) == set(h.REQUIRED_CANDLE_FIELDS))
            check(all(type(v) is float for k, v in row.items() if k != "timestamp"))
        dates = h.validate_grid({symbol: rows})
        check(dates[0] == first and dates[-1] == "2026-12-26T00:00:00Z")
        source_hashes[symbol] = digest(rows)
        check(snap["coverage"][symbol]["normalized_sha256"] == source_hashes[symbol])
        selected[symbol] = rows[dates.index(new["start"]):]
    grid = h.validate_grid(selected)
    pins = dict(source_snapshot_sha256=_sha(raw), source_manifest_sha256=digest(old),
                candidate_manifest_sha256=digest(new), source_series_sha256=source_hashes,
                series_sha256={s: digest(v) for s, v in selected.items()})
    return pins, selected, grid


def prepare(scope, raw, original, candidate, recorded):
    """Recorded = independently retained five-field canonical digest projection."""
    h._require(type(scope) is str and scope in h.WINDOWS)
    pins, selected, grid = _lineage(raw, original, candidate)
    h._require(canonical(pins) == recorded)
    first, _, end, n = h.WINDOWS[scope]
    left, right = (grid.index(d + "T00:00:00Z") for d in (first, end))
    h._require(right - left == n)
    series = {s: rows[left:right] for s, rows in selected.items()}
    obj = dict(scope=scope, source=h.SOURCE, origin=digest(pins), series=series)
    record = dict(scope=scope, source=h.SOURCE, origin=obj["origin"],
                  package_sha256=digest(obj), runtime=h._runtime(),
                  series_sha256={s: digest(v) for s, v in series.items()},
                  window=h.WINDOWS[scope], warmup=99, cells=list(h._plan(scope)))
    package, frozen = canonical(obj), canonical(record)
    h._check(scope, package, frozen)
    return package, frozen
