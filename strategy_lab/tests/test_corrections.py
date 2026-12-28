import hashlib
import sys
from pathlib import Path
import json
import unittest
from http.client import IncompleteRead
from math import sqrt
from unittest.mock import Mock

from test_backtest import bars, run
from test_ingest import manifest
from strategy_lab import runner as r
from strategy_lab.adapters import adapt_coinbase_products
from strategy_lab.backtest import simulate, validate_grid
from strategy_lab.benchmarks import buy_and_hold, equal_weight, simple_trend
from strategy_lab.data import validate_data_manifest
from strategy_lab.ingest import collect
from strategy_lab.registry import validate_instrument


def window(rows, signal, warmup=2, delay=0, mode="indicator", **costs):
    return simulate({"a": rows}, signal, start=rows[2]["timestamp"],
                    end=rows[-1]["timestamp"], initial_cash=100,
                    history_mode=mode, warmup=warmup, delay=delay, fee_bps=costs.get("fee", 0),
                    slippage_bps=costs.get("slip", 0))


class Corrections(unittest.TestCase):
    def test_equal_start(self):
        rows = bars([1, 2, 3, 5, 10, 100])
        for signal, mode in ((simple_trend(3), "indicator"), (buy_and_hold("a"), "evaluation"),
                             (equal_weight(30), "evaluation")):
            x = window(rows, signal, mode=mode)
            self.assertEqual([v["equity"] for v in x["ledger"]], [100, 100, 200])
            self.assertEqual(x["trades"][0]["quantity"], 20)
        self.assertEqual(window(rows, buy_and_hold("a"), 0)["metrics"]["days"], 3)
        for n in (0, 1, 3):
            with self.assertRaises(ValueError):
                window(rows, simple_trend(3), n)
        with self.assertRaises(ValueError):
            window([rows[0], *rows[2:]], buy_and_hold("a"), 3)

    def test_phase_and_equality(self):
        f = equal_weight(30)
        self.assertEqual([i for i in range(1, 64) if f({"a": (1,) * i})], [1, 31, 61])
        self.assertEqual(simple_trend(2)({"a": (2, 2)}), {})
        rows = bars(list(range(1, 38)))
        x = simulate({"a": rows, "b": bars([1]*37)}, f, initial_cash=100,
                     fee_bps=0, slippage_bps=0, warmup=2, history_mode="evaluation",
                     start=rows[2]["timestamp"], end=rows[-1]["timestamp"])
        self.assertEqual(sorted(set(t["execution_date"] for t in x["trades"])),
                         [rows[i]["timestamp"] for i in (3, 33)])

    def test_delayed_queue(self):
        seen = []

        def switch(h):
            seen.append(h["a"])
            return {"a": len(seen) % 2}

        rows = bars([1, 2, 3, 4, 5, 6, 7, 8])
        x = window(rows, switch, delay=1)
        self.assertEqual(seen, [(1, 2, 3), (1, 2, 3, 4), (1, 2, 3, 4, 5)])
        self.assertEqual([(t["signal_date"], t["open_price"], t["side"]) for t in x["trades"]],
                         [(rows[i]["timestamp"], i+3, side)
                          for i, side in enumerate(("buy", "sell", "buy"), 2)])
        self.assertEqual(x["ledger"][-1]["equity"], 120)
        with self.assertRaises(ValueError):
            window(rows, switch, delay=True)

    def test_conservation(self):
        for lag in (0, 1):
            for fee, slip in r.COSTS:
                x = window(bars([10]*12), lambda h: {"a": len(h["a"]) % 2},
                           delay=lag, fee=fee, slip=slip)
                balance = 100
                for trade in x["trades"]:
                    side = 1 if trade["side"] == "buy" else -1
                    gross = trade["quantity"] * 10
                    balance -= gross * (slip/10000 + fee/10000*(1+side*slip/10000))
                self.assertAlmostEqual(x["ledger"][-1]["equity"], balance)
                self.assertEqual(x["trades"][0]["execution_date"], bars([10]*5)[3+lag]["timestamp"])

    def test_metrics_boundary(self):
        for n in (364, 365):
            m = run({"a": bars([1, 1, 2] + [1]*(n-3))}, buy_and_hold("a"))["metrics"]
            avg = .5/n
            std = sqrt((1.25 - n*avg**2)/(n-1))
            for key, expected in (("annualized_return", 0), ("annualized_volatility", std*sqrt(365)),
                                  ("sharpe_zero_rf", avg/std*sqrt(365)),
                                  ("sortino_zero_target", avg/sqrt(.25/n)*sqrt(365))):
                self.assertAlmostEqual(m[key], expected if n == 365 else None)
            self.assertEqual(m["gross_turnover"], 1)
        flat = run({"a": bars([1]*365)}, buy_and_hold("a"))["metrics"]
        self.assertIsNone(flat["sharpe_zero_rf"])
        self.assertIsNone(flat["sortino_zero_target"])
        for prices in ([10, 10, 10000], [1, 1, 1e100]):
            self.assertIsNone(run({"a": bars(prices)}, buy_and_hold("a"))["metrics"]["annualized_return"])

    def test_recovery(self):
        m = run({"a": bars([1, 1, .5, .8, 1, 2, 1])}, buy_and_hold("a"))["metrics"]
        self.assertEqual((m["longest_completed_recovery_days"], m["current_underwater_days"]), (3, 1))

    def test_rejections(self):
        rows = bars([1, 1])
        with self.assertRaises(ValueError):
            run({"a": rows, "b": rows}, lambda _: {"a": .6, "b": .6})
        rows[1]["volume"] = 0
        with self.assertRaises(ValueError):
            run({"a": rows}, buy_and_hold("a"))
        with self.assertRaises(ValueError):
            validate_grid({"a": bars([10**1000])})
        with self.assertRaises(ValueError):
            validate_grid({"a": [dict(rows[0], timestamp="2020-01-01T01:00:00Z")]})

    def test_contract(self):
        for change in (dict(timezone="Europe/Paris"), dict(extra=True),
                       dict(start="2026-01-01T01:00:00Z")):
            with self.assertRaises(ValueError):
                validate_data_manifest(dict(manifest(), **change))
        x = collect(manifest(), manifest()["end"], Mock(side_effect=IncompleteRead(b"")))
        self.assertEqual(x["data_status"], "blocked")

    def test_status(self):
        for change in ({}, dict(status=""), dict(status="new"), dict(status="online", is_disabled=True),
                       dict(status="online", trading_disabled=True), dict(status="online", trading_status="offline")):
            item = dict(product_id="A-B", **change)
            record, = adapt_coinbase_products({"products": [item]}, as_of="2000-01-01T00:00:00Z")
            self.assertIn(record["status"], ("inactive", "unknown"))
            with self.assertRaises(ValueError):
                validate_instrument(dict(record, status="delisted"))


class Runner(unittest.TestCase):
    def setUp(self):
        self.m, self.rows = r.synthetic_window()
        self.rev = "a"*40
        self.seg = [dict(name="development", start=r.stamp(101), end=r.stamp(110)),
                    dict(name="validation", start=r.stamp(110), end=r.stamp(120))]
        self.e = r.freeze(self.m, "trend-100", [0, 0], 1, self.seg, self.rev)
        self.record = dict(synthetic_only=True, scope="development", revision=self.rev,
                           experiment_sha256=r.digest(self.e), manifest_sha256=r.digest(self.m),
                           series_sha256=self.m["series_sha256"])

    def execute(self, **overrides):
        params = dict(experiment=self.e, series=self.rows, revision=self.rev,
                      scope="development", approval=self.record)
        return r.run(**dict(params, **overrides))

    def test_filter_and_envelope(self):
        self.assertEqual(self.rows[r.A], r.fixture()[r.A][2:])
        self.assertEqual(self.rows[r.B], r.fixture()[r.B][:-2])
        self.assertEqual(self.m["source_sha256"][r.A], r.digest(r.fixture()[r.A]))
        x = self.execute()
        self.assertEqual(x, self.execute())
        y = json.loads(x)
        checksum = y.pop("result_sha256")
        self.assertEqual(checksum, r.digest(y))
        self.assertEqual(y["runtime"], dict(implementation=sys.implementation.name, version=sys.version))
        self.assertEqual(y["execution_model"], dict(history_mode="indicator", interval="1d",
                                                    signal="close", fill="open", lag_bars=2))
        self.assertTrue(y["research_only"])
        self.assertEqual(y["cost_label"], "diagnostic zero-cost")
        self.assertEqual(y["result"]["metrics"]["days"], 9)

    def test_approval(self):
        for record in [None, {}, dict(self.record, extra=True)] + [
                dict(self.record, **{k: "wrong"}) for k in self.record]:
            with self.assertRaises(ValueError):
                self.execute(approval=record)
        for scope in ("validation", "retrospective", "prospective"):
            with self.assertRaises(ValueError):
                self.execute(scope=scope)
        with self.assertRaises(ValueError):
            self.execute(revision="b"*40)

    def reject_bound(self, experiment):
        e = dict(experiment)
        if "hashes" in e:
            hashes = e["hashes"].copy()
            for key in hashes.keys() & e.keys():
                hashes[key] = r.digest(e[key])
            e["hashes"] = hashes
        m = e.get("manifest", self.m)
        record = dict(self.record, experiment_sha256=r.digest(e),
                      manifest_sha256=r.digest(m), series_sha256=m["series_sha256"])
        with self.assertRaises(ValueError):
            self.execute(experiment=e, approval=record)

    def test_module_hashes(self):
        modules = {"__init__.py", "runner.py", "data.py", "benchmarks.py", "backtest.py"}
        fields = {"manifest", "strategy", "cost", "delay", "warmup", "segments",
                  "initial_cash", "metrics", "policy"}
        hashes = self.e["hashes"]
        self.assertEqual(set(hashes), modules | fields)
        for name in modules:
            path = Path(__file__).resolve().parents[1] / name
            self.assertEqual(hashes[name], hashlib.sha256(path.read_bytes()).hexdigest())
            self.reject_bound(dict(self.e, hashes={**hashes, name: "0"*64}))
        self.reject_bound(dict(self.e, hashes={k: hashes[k] for k in fields}))

    def test_schema(self):
        for change in (dict(status="promoted"), dict(strategy="custom"), dict(delay=2),
                       dict(cost=[1, 2]), dict(warmup=98), dict(hashes={}), dict(schema="v1"),
                       dict(manifest=dict(self.m, quote="USD")), dict(manifest=dict(self.m, coverage="blocked"))):
            with self.subTest(change=list(change)):
                self.reject_bound(dict(self.e, **change))
        for key in self.e:
            with self.subTest(missing=key):
                self.reject_bound({k: v for k, v in self.e.items() if k != key})

    def test_segments(self):
        for change in (dict(start=r.stamp(109)), dict(end=r.stamp(109)), dict(end=r.stamp(110)),
                       dict(name="retrospective"), dict(start="2000-05-01T01:00:00Z")):
            with self.subTest(change=change):
                self.reject_bound(dict(self.e, segments=[self.seg[0], dict(self.seg[1], **change)]))
        self.reject_bound(dict(self.e, segments=list(reversed(self.seg))))

    def test_reviewed_comparators(self):
        for name in ("cash", "hold-a", "equal-hold", "equal-30", "equal-daily", "trend-100"):
            e = r.freeze(self.m, name, [10, 5], 0, self.seg, self.rev)
            record = dict(self.record, experiment_sha256=r.digest(e), scope="validation")
            y = json.loads(self.execute(experiment=e, approval=record, scope="validation"))
            self.assertEqual(y["execution_model"]["history_mode"],
                             "indicator" if name == "trend-100" else "evaluation")
            self.assertEqual(y["cost_label"], "hypothetical")
            self.assertEqual(y["result"]["ledger"][0]["cash"], 100)
            self.assertEqual(y["result"]["timing"], "diagnostic zero-latency")

    def test_grid(self):
        source = r.fixture()
        source[r.A].pop(1)
        with self.assertRaises(ValueError):
            r.common_window(source, [r.A, r.B])
        for rows in ({r.A: self.rows[r.A]}, dict(self.rows, BTC=self.rows[r.A]),
                     {**self.rows, r.A: self.rows[r.A][1:]}):
            with self.assertRaises(ValueError):
                self.execute(series=rows)
        self.rows[r.A][0]["volume"] += 1
        with self.assertRaises(ValueError):
            self.execute()

    def test_changed_source(self):
        source = r.fixture()
        source[r.A][102]["volume"] += 1
        m, rows = r.common_window(source, [r.A, r.B])
        self.assertNotEqual(m["source_sha256"], self.m["source_sha256"])
        self.assertNotEqual(m["series_sha256"], self.m["series_sha256"])
        with self.assertRaises(ValueError):
            self.execute(series=rows)


class WindowTests(unittest.TestCase):
    def test_intersection(self):
        src = {"a": bars([2]*8), "b": bars([3]*7)[1:], "c": bars([4]*9)[3:]}
        m, rows = r.common_window(src, list(src))
        self.assertEqual((m["start"], m["end"]), ("2020-01-04T00:00:00Z", "2020-01-08T00:00:00Z"))
        self.assertEqual(rows, {"a": src["a"][3:7], "b": src["b"][2:], "c": src["c"][:4]})
        for key, data in (("source_sha256", src), ("series_sha256", rows)):
            for name, candles in data.items():
                raw = json.dumps(candles, sort_keys=True, separators=(",", ":")).encode()
                self.assertEqual(m[key][name], hashlib.sha256(raw).hexdigest())
        reversed_src = {k: [dict(reversed(row.items())) for row in src[k]] for k in reversed(src)}
        self.assertEqual(r.digest([m, rows]), r.digest(r.common_window(reversed_src, list(reversed(src)))))

    def test_invalid_sources(self):
        a = bars([1]*6)
        src = {"a-test": a, "b-test": a[3:]}
        for ids in ([], ["a-test"], ["a-test", "b-usd"], ["a-test", "a-test"]):
            with self.assertRaises(ValueError):
                r.common_window(src, ids)
        for bad in ([], a[:3], [a[0], *a[2:]], [a[0], *a], a[::-1],
                    [dict(a[0], timestamp="badZ"), *a[1:]], [*bars([0]), *a[1:]],
                    [dict(a[0], high=0), *a[1:]]):
            with self.assertRaises(ValueError):
                r.common_window({**src, "a-test": bad}, list(src))

    def test_manifest_messages(self):
        for field in ("start", "end"):
            for value, reason in (("2026-01-02T03:00:00Z", "requires UTC midnight"),
                                  ("2026-02-31T00:00:00Z", "is not valid ISO-8601")):
                with self.assertRaisesRegex(ValueError, f"^{field} {reason}$"):
                    validate_data_manifest({**manifest(), field: value})

    def test_wrapped_clocks(self):
        rows = bars(list(range(1, 171)))
        series = {"a": rows, "b": bars([10]*170)}
        dates = [row["timestamp"] for row in rows]
        args = dict(initial_cash=100, fee_bps=0, slippage_bps=0, warmup=99,
                    start=dates[99], end=dates[-1], delay=1)
        for mode in (None, "unknown", True):
            with self.assertRaises(ValueError):
                simulate(series, buy_and_hold("a"), history_mode=mode, **args)
        for signal, mode, expected in ((buy_and_hold("a"), "evaluation", [101]),
                                       (equal_weight(30), "evaluation", [101, 131, 161]),
                                       (simple_trend(100), "indicator", None)):
            direct = simulate(series, signal, history_mode=mode, **args)
            wrapped = simulate(series, lambda h: signal(h), history_mode=mode, **args)
            self.assertEqual(wrapped, direct)
            self.assertEqual(direct["trades"][0]["execution_date"], dates[101])
            if mode == "evaluation":
                fills = sorted({t["execution_date"] for t in direct["trades"]})
                self.assertEqual(fills, [dates[i] for i in expected])
            changed = dict(series, a=rows[:140] + bars([9]*170)[140:])
            other = simulate(changed, lambda h: signal(h), history_mode=mode, **args)
            self.assertEqual(other["ledger"][:41], direct["ledger"][:41])
