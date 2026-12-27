"""Generated-only fixtures and deliberately non-production host double."""
import json
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from strategy_lab import historical_runner as h
from strategy_lab.runner import canonical, digest


def fixture(scope):
    first, _, _, n = h.WINDOWS[scope]
    series = {}
    for symbol, slope in zip(h.ASSETS, (1, 0, -1)):
        rows = []
        for i in range(n):
            price = 1000 + slope*i
            stamp = (date.fromisoformat(first) + timedelta(days=i)).isoformat()
            rows.append(dict(timestamp=stamp+"T00:00:00Z", open=price, high=price,
                             low=price, close=price, volume=10))
        series[symbol] = rows
    return dict(scope=scope, source=h.SOURCE, origin=digest("generated"), series=series)


def freeze(obj):
    scope = obj["scope"]
    return canonical(dict(scope=scope, source=obj["source"], origin=obj["origin"],
                          package_sha256=digest(obj), runtime=h._runtime(),
                          series_sha256={s: digest(v) for s, v in obj["series"].items()},
                          window=h.WINDOWS[scope], warmup=99, cells=list(h._plan(scope))))


class FakeHost:
    """One external journal per synthetic campaign. Identity tokens only in tests."""
    def __init__(self, obj):
        self.scope = obj["scope"]
        self.raw, self.record = canonical(obj), freeze(obj)
        self.token = object()
        self.events = []
        self.pending = {c["id"] for c in h._plan(self.scope)}
        self.isolated = self.current = True
        self.dev_frozen = False

    def execute(self, key, token):
        if (token is not self.token or not self.isolated or not self.current
                or self.scope == "VAL" and not self.dev_frozen or key not in self.pending):
            self.events.append((key, "refused"))
            raise PermissionError
        self.pending.remove(key)
        self.events.append((key, "started"))
        try:
            output = h._compute(self.scope, self.raw, self.record, key)
        except BaseException as exc:
            status = "aborted" if str(exc) == "zero-volume fill prohibited" else "failed"
            self.events.append((key, status))
            raise
        self.events.append((key, "succeeded"))
        return output

    def finish(self):
        self.current = False
        self.events.extend((key, "missing") for key in sorted(self.pending))


class HistoricalTests(unittest.TestCase):
    def test_closed(self):
        for args in ((), (None,), ({"approved": True},), ("arbitrary", "revision")):
            with self.assertRaises(PermissionError):
                h.launch(*args)

    def test_matrix(self):
        expected = [f"MSL-HIST-01/{s}/B0{b}/D{d}/K{k}" for s in ("DEV", "VAL")
                    for b in range(6) for d in range(2) for k in range(4)]
        self.assertEqual(list(h.IDS), expected)
        for scope, days, start, last in (("DEV", 829, "2021-09-24", "2023-12-31"),
                                         ("VAL", 366, "2024-01-01", "2024-12-31")):
            host = FakeHost(fixture(scope))
            host.dev_frozen = True
            for key in sorted(host.pending):
                _, _, b, d, k = key.split("/")
                lag = 1 + int(d[-1])
                out = host.execute(key, host.token)
                r = out["result"]
                self.assertEqual(out["result_sha256"], digest(r))
                self.assertEqual(out["envelope_sha256"], digest(out["envelope"]))
                self.assertEqual((r["fee_bps"], r["slippage_bps"]),
                                 [(0, 0), (10, 5), (25, 10), (50, 25)][int(k[-1])])
                ledger = r["ledger"]
                self.assertEqual((r["warmup"], len(ledger)), (99, days))
                self.assertEqual((ledger[0]["date"][:10], ledger[-1]["date"][:10]), (start, last))
                self.assertEqual(ledger[0]["cash"], 10000)
                self.assertEqual(r["metrics"]["ending_nav"], ledger[-1]["equity"])
                if b == "B00":
                    self.assertFalse(r["trades"])
                    self.assertEqual(r["metrics"]["ending_nav"], 10000)
                    self.assertIsNone(r["metrics"]["sharpe_zero_rf"])
                    continue
                self.assertEqual(r["trades"][0]["execution_date"], ledger[lag]["date"])
                signals = {t["signal_date"] for t in r["trades"]}
                self.assertEqual(min(signals), ledger[0]["date"])
                if b in ("B01", "B02"):
                    self.assertEqual(len(signals), 1)
                    self.assertEqual(len(r["trades"]), 1 if b == "B01" else 3)
                if b == "B03":
                    self.assertEqual(signals, {row["date"] for row in ledger[:-lag:30]})
                if b == "B05":
                    self.assertEqual({t["instrument"] for t in r["trades"]}, {h.ASSETS[0]})
                    if k == "K0":
                        self.assertAlmostEqual(ledger[lag]["invested_fraction"], 1/3)
            host.finish()
            self.assertEqual([status for _, status in host.events], ["started", "succeeded"]*48)

    def test_release(self):
        host = FakeHost(fixture("VAL"))
        key = h.IDS[-1]
        with self.assertRaises(PermissionError):
            host.execute(key, host.token)
        host.dev_frozen = True
        for token in (None, {}, object(), FakeHost(fixture("DEV")).token):
            with self.assertRaises(PermissionError):
                host.execute(key, token)
        for attr in ("current", "isolated"):
            setattr(host, attr, False)
            with self.assertRaises(PermissionError):
                host.execute(key, host.token)
            setattr(host, attr, True)
        with self.assertRaises(PermissionError):
            host.execute(h.IDS[0], host.token)
        self.assertTrue(all(status == "refused" for _, status in host.events))

    def test_attempts(self):
        obj = fixture("DEV")
        obj["series"][h.ASSETS[0]][100]["volume"] = 0
        host = FakeHost(obj)
        key = h.IDS[8]
        with self.assertRaisesRegex(ValueError, "zero-volume"):
            host.execute(key, host.token)
        self.assertEqual(host.events[-1], (key, "aborted"))
        with self.assertRaises(PermissionError):
            host.execute(key, host.token)
        host.execute(h.IDS[0], host.token)
        with self.assertRaises(PermissionError):
            host.execute(h.IDS[0], host.token)
        host.raw = b"{}"
        with self.assertRaises(ValueError):
            host.execute(h.IDS[1], host.token)
        self.assertEqual(host.events[-1][1], "failed")
        host.finish()
        self.assertEqual(sum(status == "missing" for _, status in host.events), 45)

    def test_bindings(self):
        host = FakeHost(fixture("DEV"))
        for path, value in [(("runtime", "python"), "other"), (("scope",), "VAL"),
                            (("runtime", "modules", "data.py"), "changed"),
                            (("series_sha256", h.ASSETS[0]), "changed"),
                            (("package_sha256",), "changed"), (("origin",), "other"),
                            (("window", 0), "2025-01-01"), (("cells", 40, "lookback"), 99),
                            (("cells", 40, "history_mode"), "evaluation"),
                            (("cells", 0, "fee_bps"), False), (("cells", 0, "id"), "other"),
                            (("cells", 0, "delay"), 1), (("cells",), [])]:
            record = json.loads(host.record)
            target = record
            for part in path[:-1]:
                target = target[part]
            target[path[-1]] = value
            with self.assertRaises(ValueError):
                h._compute("DEV", host.raw, canonical(record), h.IDS[40])
        with self.assertRaises(TypeError):
            h._compute("DEV", host.raw, host.record, h.IDS[40], signal=lambda x: {})
        with self.assertRaises(ValueError):
            h._compute("VAL", host.raw, host.record, h.IDS[-1])

    def test_invalid_packages_even_with_matching_hashes(self):
        for change in (lambda x: x.update(source="other"),
                       lambda x: x["series"].update(USD=[]),
                       lambda x: x.update(extra=True)):
            obj = fixture("VAL")
            change(obj)
            with self.assertRaises(ValueError):
                h._check("VAL", canonical(obj), freeze(obj))
        for change in (lambda r: r.pop(), lambda r: r.append(r[-1]),
                       lambda r: r[1].update(timestamp=r[0]["timestamp"]),
                       lambda r: r[-1].update(timestamp="2025-01-01T00:00:00Z"),
                       lambda r: r[0].update(timestamp="2026-01-01T00:00:00Z"),
                       lambda r: r[0].update(volume=True), lambda r: r[0].update(low=0),
                       lambda r: r[0].update(close="1000"), lambda r: r[0].update(extra=1)):
            obj = fixture("VAL")
            change(obj["series"][h.ASSETS[0]])
            with self.assertRaises(ValueError):
                h._check("VAL", canonical(obj), freeze(obj))

    def test_replay_and_prefix(self):
        obj = fixture("DEV")
        def replay():
            host = FakeHost(obj)
            return host.execute(h.IDS[46], host.token)
        original = replay()
        self.assertEqual(original, replay())
        obj["series"][h.ASSETS[0]][300].update(low=10, close=10)
        changed = replay()
        self.assertEqual(original["result"]["ledger"][:201], changed["result"]["ledger"][:201])
        self.assertNotEqual(original["result_sha256"], changed["result_sha256"])


class Sensitivity(unittest.TestCase):
    def setUp(self):
        self.obj = fixture("VAL")

    def test_rules(self):
        for rows in self.obj["series"].values():
            for row in rows:
                row.update(open=100, high=100, low=100, close=100)
        btc = self.obj["series"][h.ASSETS[0]]
        btc[0].update(low=50, close=50)
        btc[100].update(high=200, close=200)
        btc[101].update(open=200, high=200)

        def ledger(b):
            key = f"MSL-HIST-01/VAL/B0{b}/D0/K0"
            return h._compute("VAL", canonical(self.obj), freeze(self.obj), key)["result"]["ledger"]

        hold, daily, trend = map(ledger, (1, 4, 5))
        self.assertAlmostEqual(hold[1]["equity"], 20000)
        self.assertAlmostEqual(hold[2]["equity"], 10000)
        # One third doubles. At the second open reset to thirds before BTC halves.
        self.assertAlmostEqual(daily[1]["equity"], 10000 * 4/3)
        self.assertAlmostEqual(daily[2]["equity"], 10000 * 4/3 * 5/6)
        # BTC mean 99.5 (last 99 mean 100), others tie. Two sleeves stay cash.
        self.assertAlmostEqual(trend[1]["cash"], 20000/3)
        self.assertAlmostEqual(trend[1]["equity"], 40000/3)
        self.assertAlmostEqual(trend[2]["equity"], 40000/3 * 5/6)
        self.assertAlmostEqual(trend[3]["invested_fraction"], 0)

    def rejected(self, prefix=b""):
        record = json.loads(freeze(self.obj))
        # Mirror the kernel's projection even for a wrong source or fourth asset.
        record["source"] = h.SOURCE
        record["series_sha256"] = {s: digest(self.obj["series"][s]) for s in h.ASSETS}
        with self.assertRaises(ValueError):
            h._check("VAL", prefix + canonical(self.obj), canonical(record))

    def test_size(self):
        for rows in self.obj["series"].values():
            rows.append(dict(rows[-1], timestamp="2025-01-01T00:00:00Z"))
        self.rejected()

    def test_assets(self):
        self.obj["series"]["extra"] = self.obj["series"][h.ASSETS[0]]
        self.rejected()

    def test_source(self):
        self.obj["source"] = "other"
        self.rejected()

    def test_origin(self):
        self.obj["origin"] = ""
        self.rejected()

    def test_bytes(self):
        self.rejected(b" ")

    def test_modules(self):
        import hashlib
        names = "__init__.py historical_runner.py runner.py benchmarks.py backtest.py data.py".split()
        self.assertEqual(h._runtime()["modules"], {
            n: hashlib.sha256(Path(h.__file__).with_name(n).read_bytes()).hexdigest()
            for n in names})
