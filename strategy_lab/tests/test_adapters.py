import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from strategy_lab.adapters import (
    adapt_coinbase_products,
    adapt_revolut_x_markets,
    adapt_robinhood_assets,
    build_snapshot,
)
from strategy_lab.registry import validate_snapshot


class AdapterTests(unittest.TestCase):
    def test_coinbase_usdc_spot_and_derivative_filtering(self):
        payload = {
            "products": [
                {"product_id": "BTC-USDC", "base_currency_id": "BTC", "quote_currency_id": "USDC", "product_type": "SPOT", "status": "online", "volume_24h": 1000},
                {"product_id": "ETH-EUR", "product_type": "SPOT", "status": "online"},
                {"product_id": "BTC-PERP", "product_type": "FUTURE", "status": "online"},
            ]
        }
        records = adapt_coinbase_products(payload, as_of="2026-12-27T00:00:00Z")
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["quote_currency"], "USDC")
        self.assertTrue(records[0]["usdc_preferred"])

    def test_revolut_symbol_fallback(self):
        payload = {"markets": [{"symbol": "SOL/USDC", "status": "active", "quote_volume": 50}]}
        records = adapt_revolut_x_markets(payload, as_of="2026-12-27T00:00:00Z")
        self.assertEqual(records[0]["underlying"], "SOL")
        self.assertEqual(records[0]["quote_currency"], "USDC")

    def test_robinhood_keeps_tokens_separate(self):
        payload = {"assets": [
            {"id": "aapl-token", "symbol": "AAPL", "type": "stock_token", "currency": "USD", "status": "tradable"},
            {"id": "btc", "symbol": "BTC", "type": "crypto", "currency": "USD", "status": "tradable"},
        ]}
        records = adapt_robinhood_assets(payload, as_of="2026-12-27T00:00:00Z")
        self.assertEqual(records[0]["instrument_type"], "classic_stock_token")
        self.assertEqual(records[0]["asset_class"], "equity_token")
        self.assertEqual(records[1]["instrument_type"], "spot")

    def test_robinhood_chain_assets_use_token_symbol_and_active_mapping(self):
        payload = {"assets": [{
            "id": "0xabc", "tokenSymbol": "CRM",
            "tokenName": "Salesforce • Robinhood Token",
            "status": "ASSET_STATUS_ACTIVE",
        }]}
        records = adapt_robinhood_assets(payload, as_of="2026-12-27T00:00:00Z")
        self.assertEqual(records[0]["symbol"], "CRM")
        self.assertEqual(records[0]["underlying"], "CRM")
        self.assertEqual(records[0]["asset_class"], "equity_token")
        self.assertEqual(records[0]["status"], "active")

    def test_snapshot_preserves_source_completeness(self):
        records = adapt_revolut_x_markets(
            {"markets": [{"symbol": "BTC/USDC", "status": "active"}]},
            as_of="2026-12-27T00:00:00Z",
        )
        snapshot = build_snapshot(
            snapshot_id="EU-2026-12-27T00:00:00Z",
            as_of="2026-12-27T00:00:00Z",
            source_records=records,
            source_completeness={
                "coinbase": "complete_public_api",
                "revolut_x": "complete_public_api",
                "robinhood_eu": "account_inventory_required",
            },
        )
        validate_snapshot(snapshot)
        self.assertEqual(snapshot["source_completeness"]["robinhood_eu"], "account_inventory_required")


if __name__ == "__main__":
    unittest.main()

