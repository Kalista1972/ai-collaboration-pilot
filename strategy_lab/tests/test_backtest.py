import copy
from datetime import date, timedelta
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from strategy_lab.backtest import simulate, validate_grid
from strategy_lab.benchmarks import buy_and_hold, cash, equal_weight, simple_trend


def bars(opens, closes=None):
    if closes is None:
        closes = opens
    return [{"timestamp": (date(2020,1,1)+timedelta(days=i)).isoformat()+"T00:00:00Z",
             "open": o, "close": c, "high": max(o,c), "low": min(o,c), "volume": 10}
            for i,(o,c) in enumerate(zip(opens,closes))]


def run(series, signal, fee=0, slip=0, cap=1):
    return simulate(series, signal, initial_cash=100, fee_bps=fee,
                    slippage_bps=slip, max_position_weight=cap)


class PortfolioTests(unittest.TestCase):
    def test_next_open_and_no_final_fill(self):
        x = run({"a":bars([10,20,40], [15,30,50])}, buy_and_hold("a"))
        self.assertAlmostEqual(x["ledger"][0]["equity"],100)
        self.assertAlmostEqual(x["ledger"][1]["equity"],150)
        self.assertAlmostEqual(x["ledger"][2]["equity"],250)
        self.assertEqual(len(x["trades"]),1)
        self.assertEqual(x["trades"][0]["signal_date"],"2020-01-01T00:00:00Z")
        self.assertEqual(x["trades"][0]["execution_date"],"2020-01-02T00:00:00Z")

    def test_future_prefix_invariance_and_input_integrity(self):
        a = {"a":bars([10,20,30,40])}
        original = copy.deepcopy(a)
        calls = []
        def signal(h):
            calls.append(h["a"])
            with self.assertRaises(TypeError):
                h["a"] = (999,)
            return {"a": 1 if h["a"][-1] >= 10 else 0}
        x = run(a, signal)
        self.assertEqual(calls,[(10,), (10,20), (10,20,30)])
        y = run({"a":bars([10,20,30,999])}, signal)
        self.assertEqual(x["ledger"][:3], y["ledger"][:3])
        self.assertEqual(a,original)

    def test_cash_baseline(self):
        x = run({"a":bars([10,100,2])}, cash, 20,30)
        self.assertEqual(x["metrics"]["total_return"],0)
        self.assertEqual(x["trades"],[])
        self.assertIsNone(x["metrics"]["sharpe_zero_rf"])
        self.assertIsNone(x["metrics"]["sortino_zero_target"])

    def test_round_trip_fee_and_slippage(self):
        def signal(h):
            return {"a":1} if len(h["a"])==1 else {}
        x=run({"a":bars([10,10,10])},signal,100,200)
        q=100/(10*1.02*1.01)
        self.assertAlmostEqual(x["trades"][0]["quantity"],q)
        self.assertAlmostEqual(x["ledger"][-1]["equity"],q*10*.98*.99)
        self.assertAlmostEqual(x["metrics"]["fees"],q*10*(1.02+.98)*.01)
        self.assertAlmostEqual(x["metrics"]["slippage"],q*10*.04)
        self.assertGreaterEqual(x["ledger"][-1]["cash"],0)

    def test_weight_after_cost(self):
        x=run({"a":bars([10,10]),"b":bars([20,20])},lambda _:{"a":.4,"b":.3},100,200)
        row=x["ledger"][-1]
        self.assertAlmostEqual(row["positions"]["a"]*10/row["equity"],.4)
        self.assertAlmostEqual(row["positions"]["b"]*20/row["equity"],.3)
        self.assertAlmostEqual(row["cash"]/row["equity"],.3)

    def test_rebalance_sell_before_buy(self):
        def switch(h):
            return {"a":1} if len(h["a"])==1 else {"b":1}
        x=run({"a":bars([10,10,20]),"b":bars([20,20,20])},switch,100,0)
        self.assertEqual([(t["instrument"],t["side"]) for t in x["trades"]],[("a","buy"),("a","sell"),("b","buy")])
        self.assertAlmostEqual(x["ledger"][-1]["equity"],200*.99/1.01**2)

    def test_equal_weight_rebalance_vs_hold(self):
        s={"a":bars([10,10,20,20]),"b":bars([10,10,10,10])}
        a=run(s,equal_weight())
        b=run(s,equal_weight(1))
        self.assertAlmostEqual(a["ledger"][-1]["positions"]["a"],5)
        self.assertAlmostEqual(b["ledger"][-1]["positions"]["a"],3.75)
        self.assertAlmostEqual(a["ledger"][-1]["equity"],150)
        self.assertAlmostEqual(b["ledger"][-1]["equity"],150)

    def test_trend_warmup_and_cash_sleeve(self):
        s={"a":bars([10,20,30,40]),"b":bars([40,30,20,10])}
        x=run(s,simple_trend(2))
        self.assertAlmostEqual(x["ledger"][1]["equity"],100)
        self.assertAlmostEqual(x["ledger"][2]["invested_fraction"],.5)
        self.assertEqual(x["ledger"][2]["positions"]["b"],0)

    def test_recovery_and_drawdown(self):
        x=run({"a":bars([10,10,5,10,8])},buy_and_hold("a"))
        m=x["metrics"]
        self.assertAlmostEqual(m["max_drawdown"],.5)
        self.assertEqual(m["longest_completed_recovery_days"],2)
        self.assertEqual(m["current_underwater_days"],1)
        self.assertAlmostEqual(m["total_return"],-.2)
        self.assertAlmostEqual(m["annualized_return"],.8**(365/5)-1)

    def test_invalid_targets(self):
        for weights in ({"a":1.1},{"a":-.1},{"a":True},{"a":float("nan")},{"z":1}):
            with self.subTest(weights=weights), self.assertRaises(ValueError):
                run({"a":bars([10,10])},lambda _:weights)
        with self.assertRaises(ValueError):
            run({"a":bars([10,10])},lambda _:{"a":.6},cap=.5)

    def test_invalid_grid(self):
        batch=bars([10,10,10])
        for series in ({"a":[batch[0],batch[2]]},{"a":[batch[0],batch[0]]},
                       {"a":batch,"b":batch[:2]}, {"a":list(reversed(batch))},
                       {"a":bars([0,10])},{"a":bars([10,float("inf")])}):
            with self.subTest(series=series),self.assertRaises(ValueError):
                validate_grid(series)

    def test_invalid_costs_and_single_day(self):
        for fee, slip in ((-1,0),(0,float("inf")),(10000,0),(True,0)):
            with self.assertRaises(ValueError):
                run({"a":bars([10,10])}, cash,fee,slip)
        x=run({"a":bars([10])},lambda _:self.fail("signal cannot execute"))
        self.assertEqual(x["metrics"]["days"],1)
        self.assertIsNone(x["metrics"]["annualized_volatility"])

    def test_determinism_and_no_spurious_trades(self):
        s={"a":bars([10]*5),"b":bars([10]*5)}
        a=run(s,equal_weight(1))
        self.assertEqual(a,run(s,equal_weight(1)))
        self.assertEqual(len(a["trades"]),2)
        self.assertFalse(a["costs_verified"])
        self.assertTrue(a["research_only"])


if __name__=="__main__":
    unittest.main()
