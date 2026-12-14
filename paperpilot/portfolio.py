"""Paper portfolio for PaperPilot.

Starts with $10,000 of virtual cash. Buys and sells execute at the live
CoinGecko price the caller fetched — this module never talks to the
network, so the math is unit-testable with mock prices. State persists
as JSON (default ./paperpilot-state.json, override with
PAPERPILOT_STATE). No fees or slippage are simulated; that is stated in
the UI and README so P&L is never mistaken for real-trading results.
"""

import json
import os
from datetime import datetime, timezone

STARTING_CASH = 10000.0


class PortfolioError(Exception):
    pass


def default_state_path():
    return os.environ.get("PAPERPILOT_STATE", "paperpilot-state.json")


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Portfolio:
    def __init__(self, cash=STARTING_CASH, positions=None, trades=None):
        self.cash = float(cash)
        # mint -> {symbol, name, qty, avg_entry_price, cost_basis_usd}
        self.positions = positions or {}
        self.trades = trades or []

    # -- persistence -------------------------------------------------------

    @classmethod
    def load(cls, path=None):
        path = path or default_state_path()
        if not os.path.exists(path):
            return cls()
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return cls(
            cash=data.get("cash", STARTING_CASH),
            positions=data.get("positions") or {},
            trades=data.get("trades") or [],
        )

    def save(self, path=None):
        path = path or default_state_path()
        data = {
            "cash": self.cash,
            "positions": self.positions,
            "trades": self.trades,
        }
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)

    def reset(self):
        self.cash = STARTING_CASH
        self.positions = {}
        self.trades = []

    # -- trading -----------------------------------------------------------

    def buy(self, mint, symbol, name, usd_amount, price, at=None):
        """Buy `usd_amount` worth of a token at `price`. Returns the trade."""
        if price <= 0:
            raise PortfolioError("price must be positive")
        if usd_amount <= 0:
            raise PortfolioError("buy amount must be positive")
        if usd_amount > self.cash:
            raise PortfolioError(
                "insufficient virtual cash: have $%.2f, tried to buy $%.2f"
                % (self.cash, usd_amount)
            )
        qty = usd_amount / price
        self.cash -= usd_amount
        pos = self.positions.get(mint)
        if pos is None:
            pos = {
                "symbol": symbol,
                "name": name,
                "qty": 0.0,
                "avg_entry_price": 0.0,
                "cost_basis_usd": 0.0,
            }
            self.positions[mint] = pos
        pos["symbol"] = symbol or pos["symbol"]
        pos["name"] = name or pos["name"]
        pos["qty"] += qty
        pos["cost_basis_usd"] += usd_amount
        pos["avg_entry_price"] = pos["cost_basis_usd"] / pos["qty"]
        trade = {
            "side": "buy",
            "mint": mint,
            "symbol": symbol,
            "usd": round(usd_amount, 2),
            "qty": qty,
            "price": price,
            "at": at or _now_iso(),
        }
        self.trades.append(trade)
        return trade

    def sell(self, mint, usd_amount, price, at=None):
        """Sell `usd_amount` worth (or "all") of a held token at `price`.

        Returns the trade, including realized P&L versus average entry.
        """
        if price <= 0:
            raise PortfolioError("price must be positive")
        pos = self.positions.get(mint)
        if pos is None or pos["qty"] <= 0:
            raise PortfolioError("no open position for %s" % mint)
        held_value = pos["qty"] * price
        if usd_amount == "all":
            sell_usd = held_value
        else:
            sell_usd = float(usd_amount)
            if sell_usd <= 0:
                raise PortfolioError("sell amount must be positive")
            if sell_usd > held_value + 1e-9:
                raise PortfolioError(
                    "position is worth $%.2f; cannot sell $%.2f"
                    % (held_value, sell_usd)
                )
        qty_sold = min(pos["qty"], sell_usd / price)
        proceeds = qty_sold * price
        cost_of_sold = qty_sold * pos["avg_entry_price"]
        realized = proceeds - cost_of_sold
        self.cash += proceeds
        pos["qty"] -= qty_sold
        pos["cost_basis_usd"] -= cost_of_sold
        if pos["qty"] <= 1e-12:
            del self.positions[mint]
        trade = {
            "side": "sell",
            "mint": mint,
            "symbol": pos["symbol"],
            "usd": round(proceeds, 2),
            "qty": qty_sold,
            "price": price,
            "realized_pnl_usd": round(realized, 2),
            "at": at or _now_iso(),
        }
        self.trades.append(trade)
        return trade

    # -- valuation ---------------------------------------------------------

    def mark_to_market(self, prices):
        """Value the portfolio given {mint: current_price}.

        Positions without a price are reported with price None and
        excluded from the total, flagged via `unpriced`.
        """
        rows = []
        positions_value = 0.0
        unpriced = []
        for mint, pos in sorted(self.positions.items()):
            price = prices.get(mint)
            if price is None or price <= 0:
                unpriced.append(mint)
                rows.append(
                    {
                        "mint": mint,
                        "symbol": pos["symbol"],
                        "name": pos["name"],
                        "qty": pos["qty"],
                        "avg_entry_price": pos["avg_entry_price"],
                        "cost_basis_usd": round(pos["cost_basis_usd"], 2),
                        "current_price": None,
                        "value_usd": None,
                        "pnl_usd": None,
                        "pnl_pct": None,
                    }
                )
                continue
            value = pos["qty"] * price
            pnl = value - pos["cost_basis_usd"]
            pnl_pct = (
                pnl / pos["cost_basis_usd"] * 100.0
                if pos["cost_basis_usd"] > 0
                else 0.0
            )
            positions_value += value
            rows.append(
                {
                    "mint": mint,
                    "symbol": pos["symbol"],
                    "name": pos["name"],
                    "qty": pos["qty"],
                    "avg_entry_price": pos["avg_entry_price"],
                    "cost_basis_usd": round(pos["cost_basis_usd"], 2),
                    "current_price": price,
                    "value_usd": round(value, 2),
                    "pnl_usd": round(pnl, 2),
                    "pnl_pct": round(pnl_pct, 2),
                }
            )
        total = self.cash + positions_value
        return {
            "cash_usd": round(self.cash, 2),
            "positions_value_usd": round(positions_value, 2),
            "total_value_usd": round(total, 2),
            "total_pnl_usd": round(total - STARTING_CASH, 2),
            "total_pnl_pct": round(
                (total - STARTING_CASH) / STARTING_CASH * 100.0, 2
            ),
            "positions": rows,
            "unpriced": unpriced,
            "trades": self.trades,
        }
