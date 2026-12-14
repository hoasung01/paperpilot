"""Unit tests for PaperPilot portfolio math (mock prices, no network)."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

from paperpilot.portfolio import STARTING_CASH, Portfolio, PortfolioError

MINT = "Mint1111111111111111111111111111111111111"
MINT2 = "Mint2222222222222222222222222222222222222"


class TestBuySell(unittest.TestCase):
    def test_starts_with_10000(self):
        p = Portfolio()
        self.assertEqual(p.cash, STARTING_CASH)
        view = p.mark_to_market({})
        self.assertEqual(view["total_value_usd"], 10000.0)
        self.assertEqual(view["total_pnl_usd"], 0.0)

    def test_buy_deducts_cash_and_opens_position(self):
        p = Portfolio()
        trade = p.buy(MINT, "TEST", "Test Token", 1000.0, 2.0)
        self.assertEqual(trade["qty"], 500.0)
        self.assertEqual(p.cash, 9000.0)
        pos = p.positions[MINT]
        self.assertEqual(pos["qty"], 500.0)
        self.assertEqual(pos["avg_entry_price"], 2.0)
        self.assertEqual(pos["cost_basis_usd"], 1000.0)

    def test_second_buy_averages_entry(self):
        p = Portfolio()
        p.buy(MINT, "TEST", "Test Token", 1000.0, 2.0)  # 500 @ 2
        p.buy(MINT, "TEST", "Test Token", 1000.0, 4.0)  # 250 @ 4
        pos = p.positions[MINT]
        self.assertEqual(pos["qty"], 750.0)
        self.assertAlmostEqual(pos["avg_entry_price"], 2000.0 / 750.0)

    def test_buy_more_than_cash_raises(self):
        p = Portfolio()
        with self.assertRaises(PortfolioError):
            p.buy(MINT, "TEST", "Test Token", 10000.01, 1.0)
        self.assertEqual(p.cash, STARTING_CASH)
        self.assertEqual(p.positions, {})

    def test_buy_nonpositive_amount_or_price_raises(self):
        p = Portfolio()
        with self.assertRaises(PortfolioError):
            p.buy(MINT, "TEST", "Test Token", 0, 1.0)
        with self.assertRaises(PortfolioError):
            p.buy(MINT, "TEST", "Test Token", 100.0, 0)

    def test_sell_all_realizes_profit(self):
        p = Portfolio()
        p.buy(MINT, "TEST", "Test Token", 1000.0, 2.0)  # 500 units
        trade = p.sell(MINT, "all", 3.0)  # proceeds 1500
        self.assertEqual(trade["usd"], 1500.0)
        self.assertEqual(trade["realized_pnl_usd"], 500.0)
        self.assertEqual(p.cash, 10500.0)
        self.assertNotIn(MINT, p.positions)

    def test_partial_sell_keeps_remainder(self):
        p = Portfolio()
        p.buy(MINT, "TEST", "Test Token", 1000.0, 2.0)  # 500 units
        trade = p.sell(MINT, 300.0, 3.0)  # sells 100 units
        self.assertEqual(trade["qty"], 100.0)
        self.assertEqual(trade["realized_pnl_usd"], 100.0)
        pos = p.positions[MINT]
        self.assertEqual(pos["qty"], 400.0)
        self.assertEqual(pos["cost_basis_usd"], 800.0)
        self.assertEqual(pos["avg_entry_price"], 2.0)
        self.assertEqual(p.cash, 9300.0)

    def test_sell_at_a_loss(self):
        p = Portfolio()
        p.buy(MINT, "TEST", "Test Token", 1000.0, 2.0)
        trade = p.sell(MINT, "all", 1.0)
        self.assertEqual(trade["realized_pnl_usd"], -500.0)
        self.assertEqual(p.cash, 9500.0)

    def test_sell_without_position_raises(self):
        p = Portfolio()
        with self.assertRaises(PortfolioError):
            p.sell(MINT, "all", 1.0)

    def test_sell_more_than_position_worth_raises(self):
        p = Portfolio()
        p.buy(MINT, "TEST", "Test Token", 1000.0, 2.0)  # worth 1000 @ 2
        with self.assertRaises(PortfolioError):
            p.sell(MINT, 1000.01, 2.0)


class TestMarkToMarket(unittest.TestCase):
    def test_pnl_dollars_and_percent(self):
        p = Portfolio()
        p.buy(MINT, "TEST", "Test Token", 1000.0, 2.0)
        view = p.mark_to_market({MINT: 2.5})
        row = view["positions"][0]
        self.assertEqual(row["value_usd"], 1250.0)
        self.assertEqual(row["pnl_usd"], 250.0)
        self.assertEqual(row["pnl_pct"], 25.0)
        self.assertEqual(view["total_value_usd"], 10250.0)
        self.assertEqual(view["total_pnl_pct"], 2.5)

    def test_unpriced_position_flagged_and_excluded(self):
        p = Portfolio()
        p.buy(MINT, "TEST", "Test Token", 1000.0, 2.0)
        p.buy(MINT2, "TWO", "Token Two", 500.0, 1.0)
        view = p.mark_to_market({MINT: 2.0})
        self.assertEqual(view["unpriced"], [MINT2])
        self.assertEqual(view["positions_value_usd"], 1000.0)
        self.assertEqual(view["total_value_usd"], 9500.0)


class TestPersistence(unittest.TestCase):
    def test_save_and_load_roundtrip(self):
        p = Portfolio()
        p.buy(MINT, "TEST", "Test Token", 1000.0, 2.0, at="2026-12-14T16:00:00Z")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            p.save(path)
            with open(path, encoding="utf-8") as handle:
                raw = json.load(handle)
            self.assertEqual(raw["cash"], 9000.0)
            loaded = Portfolio.load(path)
        self.assertEqual(loaded.cash, 9000.0)
        self.assertEqual(loaded.positions[MINT]["qty"], 500.0)
        self.assertEqual(len(loaded.trades), 1)
        self.assertEqual(loaded.trades[0]["at"], "2026-12-14T16:00:00Z")

    def test_load_missing_file_starts_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            loaded = Portfolio.load(os.path.join(tmp, "nope.json"))
        self.assertEqual(loaded.cash, STARTING_CASH)

    def test_reset(self):
        p = Portfolio()
        p.buy(MINT, "TEST", "Test Token", 1000.0, 2.0)
        p.reset()
        self.assertEqual(p.cash, STARTING_CASH)
        self.assertEqual(p.positions, {})
        self.assertEqual(p.trades, [])


if __name__ == "__main__":
    unittest.main()
