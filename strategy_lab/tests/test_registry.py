import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from strategy_lab.registry import (
    canonical_instrument_id,
    choose_crypto_pair,
    validate_instrument,
    validate_snapshot,
)


def crypto(symbol, quote="EUR", liquidity=100):
    return {
        "instrument_id": canonical_instrument_id("coinbase", f"{symbol}/{quote}", "spot", quote),
        "venue": "coinbase",
        "symbol": f"{symbol}/{quote}",
        "underlying": symbol,
        "asset_class": "crypto",
        "instrument_type": "spot",
        "quote_currency": quote,
        "status": "active",
        "available_from": "2026-01-01T00:00:00Z",
        "liquidity_24h_quote": liquidity,
    }


class RegistryTests(unittest.TestCase):
    def test_canonical_identity_is_venue_and_quote_specific(self):
        self.assertEqual(
            canonical_instrument_id("Coinbase", "BTC/USDC", "spot", "USDC"),
            "coinbase:btc-usdc:spot:usdc",
        )

    def test_usdc_is_preferred_over_more_liquid_fiat_fallback(self):
        eur = crypto("BTC", "EUR", 1_000_000)
        usdc = crypto("BTC", "USDC", 10)
        self.assertIs(choose_crypto_pair([eur, usdc], "BTC"), usdc)

    def test_most_liquid_usdc_pair_wins(self):
        low = crypto("ETH", "USDC", 20)
        high = crypto("ETH", "USDC", 40)
        self.assertIs(choose_crypto_pair([low, high], "ETH"), high)

    def test_fiat_is_fallback_when_usdc_absent(self):
        eur = crypto("SOL", "EUR", 100)
        self.assertIs(choose_crypto_pair([eur], "SOL"), eur)

    def test_stock_tokens_are_separate(self):
        record = {
            "instrument_id": "robinhood_eu:aapl:classic_stock_token:usd",
            "venue": "robinhood_eu",
            "symbol": "AAPL",
            "underlying": "AAPL",
            "asset_class": "equity_token",
            "instrument_type": "classic_stock_token",
            "quote_currency": "USD",
            "status": "active",
            "available_from": "2026-01-01T00:00:00Z",
        }
        validate_instrument(record)
        with self.assertRaises(ValueError):
            validate_instrument({**record, "venue": "coinbase"})

    def test_snapshot_rejects_duplicate_ids(self):
        record = crypto("BTC", "USDC")
        snapshot = {
            "snapshot_id": "snap-1",
            "as_of": "2026-12-27T00:00:00Z",
            "jurisdiction": "EU",
            "instruments": [record, record],
        }
        with self.assertRaises(ValueError):
            validate_snapshot(snapshot)


if __name__ == "__main__":
    unittest.main()
