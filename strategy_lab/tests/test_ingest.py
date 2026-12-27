import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from strategy_lab.ingest import collect, digest, epoch, normalize, product_id, windows, DAY


def manifest():
    return {
        "manifest_id": "test", "created_at": "2026-01-03T00:00:00Z",
        "universe_snapshot_id": "test", "instruments": ["coinbase:btc-usdc:spot:usdc"],
        "bar_interval": "1d", "start": "2026-01-01T00:00:00Z", "end": "2026-01-03T00:00:00Z",
        "sources": ["coinbase_advanced_historical_candles"],
        "required_fields": ["timestamp", "open", "high", "low", "close", "volume"],
        "missing_data_policy": "fail", "fee_model": {},
    }


def row(t):
    return {"start": str(t), "open": "10", "high": "12", "low": "9", "close": "11", "volume": "50"}


def fake(rows):
    def fetch(product, start, end):
        assert product == "BTC-USDC"
        payload = {"candles": rows(start, end)}
        return payload, digest(payload)
    return fetch


class IngestionTests(unittest.TestCase):
    def run_collect(self, rows):
        return collect(manifest(), "2026-01-03T00:00:01Z", fake(rows))

    def test_complete_reversed(self):
        result = self.run_collect(lambda a, b: [row(a + DAY), row(a)])
        self.assertEqual(result["data_status"], "pass")
        self.assertFalse(result["backtest_approved"])
        self.assertEqual(result["series"]["coinbase:btc-usdc:spot:usdc"][0]["timestamp"], manifest()["start"])

    def test_missing_and_duplicate(self):
        result = self.run_collect(lambda a, b: [row(a), row(a)])
        info = next(iter(result["coverage"].values()))
        self.assertEqual(result["data_status"], "blocked")
        self.assertEqual(info["duplicates"], 1)
        self.assertEqual(info["missing"], ["2026-01-02T00:00:00Z"])

    def test_out_of_window_blocked(self):
        result = self.run_collect(lambda a, b: [row(b)])
        self.assertEqual(result["data_status"], "blocked")
        self.assertTrue(next(iter(result["coverage"].values()))["errors"])

    def test_bad_values(self):
        for value in ("nan", "inf", "0", "-1", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize(dict(row(epoch(manifest()["start"])), close=value))

    def test_windows_and_identity(self):
        self.assertEqual(list(windows(0, 301 * DAY)), [(0, 300 * DAY), (300 * DAY, 301 * DAY)])
        with self.assertRaises(ValueError):
            product_id("coinbase:btc-usd:spot:usdc")

    def test_future_end_and_bad_alignment(self):
        with self.assertRaises(ValueError):
            collect(manifest(), "2026-01-02T00:00:00Z", fake(lambda a, b: []))
        with self.assertRaises(ValueError):
            list(windows(1, DAY))

    def test_transport_failure_blocks(self):
        def denied(*args):
            raise OSError("denied")
        result = collect(manifest(), "2026-01-03T00:00:00Z", denied)
        self.assertEqual(result["data_status"], "blocked")
        self.assertEqual(len(next(iter(result["coverage"].values()))["errors"]), 1)


if __name__ == "__main__":
    unittest.main()
