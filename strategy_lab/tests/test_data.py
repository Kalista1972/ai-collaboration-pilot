import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from strategy_lab.data import candle_key, validate_candle, validate_data_manifest


class DataContractTests(unittest.TestCase):
    def test_valid_candle_and_key(self):
        candle = {"timestamp": "2026-12-27T00:00:00Z", "open": 10, "high": 12, "low": 9, "close": 11, "volume": 100}
        validate_candle(candle)
        self.assertEqual(candle_key("x", candle), ("x", "2026-12-27T00:00:00Z"))

    def test_candle_rejects_bad_ohlc(self):
        with self.assertRaises(ValueError):
            validate_candle({"timestamp": "2026-12-27T00:00:00Z", "open": 10, "high": 9, "low": 8, "close": 11, "volume": 1})

    def test_manifest_contract(self):
        manifest = {
            "manifest_id": "m", "created_at": "2026-12-27T11:20:42Z", "universe_snapshot_id": "u",
            "instruments": ["coinbase:btc-usdc:spot:usdc"], "bar_interval": "1d",
            "start": "2021-01-01T00:00:00Z", "end": "2026-12-27T00:00:00Z",
            "sources": ["coinbase"], "required_fields": ["timestamp", "open", "high", "low", "close", "volume"],
            "missing_data_policy": "fail", "fee_model": {"status": "pending"},
        }
        validate_data_manifest(manifest)

    def test_manifest_rejects_duplicate_instruments(self):
        manifest = {"manifest_id": "m", "created_at": "2026-12-27T11:20:42Z", "universe_snapshot_id": "u", "instruments": ["x", "x"], "bar_interval": "1d", "start": "2021-01-01T00:00:00Z", "end": "2026-12-27T00:00:00Z", "sources": ["s"], "required_fields": ["timestamp", "open", "high", "low", "close", "volume"], "missing_data_policy": "fail", "fee_model": {}}
        with self.assertRaises(ValueError):
            validate_data_manifest(manifest)


if __name__ == "__main__":
    unittest.main()
