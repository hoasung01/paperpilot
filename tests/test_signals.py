"""Unit tests for PaperPilot signal scoring (mock rows, no network)."""

import os
import sys
import unittest

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

from paperpilot.signals import normalize_pools, rank_rows, score_row


def make_row(**overrides):
    row = {
        "mint": "Mint1111111111111111111111111111111111111",
        "name": "Test Token",
        "symbol": "TEST",
        "price_usd": 1.0,
        "fdv_usd": 1_000_000.0,
        "liquidity_usd": 500_000.0,
        "volume_24h_usd": 500_000.0,
        "volume_1h_usd": 20_000.0,
        "price_change_1h_pct": 0.0,
        "price_change_24h_pct": 0.0,
        "buys_1h": 50,
        "sells_1h": 50,
        "buys_24h": 1000,
        "sells_24h": 1000,
        "unique_traders_24h": 1000,
        "pool_age_hours": 100.0,
    }
    row.update(overrides)
    return row


class TestScoreRow(unittest.TestCase):
    def test_neutral_row_scores_midrange(self):
        score, reasons, flags = score_row(make_row())
        # 15 (even pressure) + 12.5 (ratio 1) + 15 (1k traders)
        # + 7.5 (flat) + ~9.5 (depth) ~= 59.5
        self.assertGreater(score, 50)
        self.assertLess(score, 70)
        self.assertEqual(flags, [])
        self.assertEqual(len(reasons), 5)

    def test_strong_momentum_scores_high(self):
        score, _, flags = score_row(
            make_row(
                buys_1h=900,
                sells_1h=100,
                volume_24h_usd=4_000_000.0,
                unique_traders_24h=20_000,
                price_change_1h_pct=25.0,
                liquidity_usd=2_000_000.0,
            )
        )
        self.assertGreater(score, 90)
        self.assertEqual(flags, [])

    def test_weak_momentum_scores_low(self):
        score, _, _ = score_row(
            make_row(
                buys_1h=10,
                sells_1h=990,
                volume_24h_usd=1_000.0,
                unique_traders_24h=5,
                price_change_1h_pct=-30.0,
                liquidity_usd=50_000.0,
            )
        )
        self.assertLess(score, 20)

    def test_thin_liquidity_caps_at_20(self):
        score, _, flags = score_row(
            make_row(
                liquidity_usd=500.0,
                volume_24h_usd=500_000.0,
                buys_1h=1000,
                sells_1h=0,
                price_change_1h_pct=50.0,
            )
        )
        self.assertEqual(score, 20.0)
        self.assertTrue(any("thin liquidity" in f for f in flags))

    def test_shallow_liquidity_caps_at_45(self):
        score, _, flags = score_row(
            make_row(
                liquidity_usd=5_000.0,
                volume_24h_usd=500_000.0,
                buys_1h=1000,
                sells_1h=0,
                price_change_1h_pct=50.0,
            )
        )
        self.assertEqual(score, 45.0)
        self.assertTrue(any("shallow" in f for f in flags))

    def test_brand_new_pool_caps_at_60(self):
        score, _, flags = score_row(
            make_row(
                pool_age_hours=0.5,
                buys_1h=1000,
                sells_1h=0,
                volume_24h_usd=2_000_000.0,
                price_change_1h_pct=50.0,
            )
        )
        self.assertEqual(score, 60.0)
        self.assertTrue(any("brand-new" in f for f in flags))

    def test_no_trades_caps_at_10(self):
        score, _, flags = score_row(
            make_row(buys_1h=0, sells_1h=0, buys_24h=0, sells_24h=0)
        )
        self.assertEqual(score, 10.0)
        self.assertTrue(any("no trades" in f for f in flags))

    def test_buy_pressure_falls_back_to_24h(self):
        score, reasons, _ = score_row(
            make_row(buys_1h=0, sells_1h=0, buys_24h=800, sells_24h=200)
        )
        self.assertTrue(any("last 24h" in r for r in reasons))
        self.assertGreater(score, 55)

    def test_score_is_deterministic(self):
        row = make_row()
        self.assertEqual(score_row(row), score_row(dict(row)))


class TestNormalizeAndRank(unittest.TestCase):
    PAYLOAD = {
        "data": [
            {
                "id": "solana_PoolA",
                "type": "pool",
                "attributes": {
                    "address": "PoolA",
                    "name": "AAA / SOL",
                    "base_token_price_usd": "0.5",
                    "fdv_usd": "1000000",
                    "reserve_in_usd": "200000",
                    "pool_created_at": "2026-12-01T00:00:00Z",
                    "price_change_percentage": {"h1": "5.0", "h24": "20.0"},
                    "transactions": {
                        "h1": {"buys": 80, "sells": 20},
                        "h24": {
                            "buys": 800,
                            "sells": 200,
                            "unique_traders": 500,
                        },
                    },
                    "volume_usd": {"h1": "10000", "h24": "200000"},
                },
                "relationships": {
                    "base_token": {"data": {"id": "solana_MintA"}},
                    "quote_token": {"data": {"id": "solana_MintSOL"}},
                    "dex": {"data": {"id": "raydium"}},
                },
            },
            {
                "id": "solana_PoolB",
                "type": "pool",
                "attributes": {
                    "address": "PoolB",
                    "name": "BBB / SOL",
                    "base_token_price_usd": "2.0",
                    "fdv_usd": None,
                    "reserve_in_usd": "300000",
                    "pool_created_at": "2026-11-01T00:00:00Z",
                    "price_change_percentage": {"h1": "-5.0", "h24": "-20.0"},
                    "transactions": {
                        "h1": {"buys": 20, "sells": 80},
                        "h24": {
                            "buys": 200,
                            "sells": 800,
                            "unique_traders": 500,
                        },
                    },
                    "volume_usd": {"h1": "10000", "h24": "200000"},
                },
                "relationships": {
                    "base_token": {"data": {"id": "solana_MintB"}},
                    "quote_token": {"data": {"id": "solana_MintSOL"}},
                    "dex": {"data": {"id": "orca"}},
                },
            },
        ],
        "included": [
            {
                "id": "solana_MintA",
                "type": "token",
                "attributes": {
                    "address": "MintA",
                    "name": "Alpha",
                    "symbol": "AAA",
                },
            },
            {
                "id": "solana_MintB",
                "type": "token",
                "attributes": {
                    "address": "MintB",
                    "name": "Beta",
                    "symbol": "BBB",
                },
            },
            {
                "id": "solana_MintSOL",
                "type": "token",
                "attributes": {
                    "address": "MintSOL",
                    "name": "Wrapped SOL",
                    "symbol": "SOL",
                },
            },
        ],
    }

    def test_normalize_extracts_fields(self):
        rows = normalize_pools(self.PAYLOAD)
        self.assertEqual(len(rows), 2)
        aaa = [r for r in rows if r["symbol"] == "AAA"][0]
        self.assertEqual(aaa["mint"], "MintA")
        self.assertEqual(aaa["price_usd"], 0.5)
        self.assertEqual(aaa["liquidity_usd"], 200000.0)
        self.assertEqual(aaa["buys_1h"], 80)
        self.assertEqual(aaa["unique_traders_24h"], 500)
        self.assertEqual(aaa["dex"], "raydium")

    def test_rank_orders_stronger_first(self):
        ranked = rank_rows(normalize_pools(self.PAYLOAD))
        self.assertEqual(ranked[0]["symbol"], "AAA")
        self.assertGreater(
            ranked[0]["signal_score"], ranked[1]["signal_score"]
        )


if __name__ == "__main__":
    unittest.main()
