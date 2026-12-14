"""PaperPilot service layer: board, token detail, paper trades.

All market data comes from the CoinGecko onchain API on the Solana
network. The momentum board merges CoinGecko's trending pools and top
pools, keeps the most-traded pool per token, and ranks by the signal
score in signals.py. Paper trades execute at the live CoinGecko token
price. Every response carries a UTC timestamp and the attribution the
UI displays.
"""

from datetime import datetime, timezone

from .coingecko import CoinGeckoClient, CoinGeckoError
from .portfolio import Portfolio, PortfolioError
from .signals import NETWORK, normalize_pools, rank_rows

ATTRIBUTION = "Data by CoinGecko API"
DISCLAIMER = (
    "Paper trading only — virtual money, no real trades are placed. "
    "Not financial advice."
)


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _client(client=None):
    return client or CoinGeckoClient()


def fetch_board(client=None, limit=20):
    """Live momentum board: trending + top Solana pools, ranked."""
    client = _client(client)
    rows = []
    sources = []
    errors = []
    for name, call in (
        ("trending_pools", client.trending_pools),
        ("top_pools", client.top_pools),
    ):
        try:
            payload = call(NETWORK)
            rows.extend(normalize_pools(payload))
            sources.append(name)
        except CoinGeckoError as exc:
            errors.append("%s: %s" % (name, exc))
    if not rows:
        return {
            "error": "could not load pools from CoinGecko",
            "details": errors,
            "captured_at": _now_iso(),
        }
    # One row per token: keep its most-traded pool.
    best_by_mint = {}
    for row in rows:
        current = best_by_mint.get(row["mint"])
        if current is None or row["volume_24h_usd"] > current["volume_24h_usd"]:
            best_by_mint[row["mint"]] = row
    ranked = rank_rows(list(best_by_mint.values()))
    return {
        "captured_at": _now_iso(),
        "network": NETWORK,
        "sources": sources,
        "warnings": errors,
        "attribution": ATTRIBUTION,
        "disclaimer": DISCLAIMER,
        "rows": ranked[:limit],
    }


def fetch_token(client, address):
    """Token detail: metadata, live price, best pool stats, links."""
    client = _client(client)
    try:
        info = client.token_info(NETWORK, address)
    except CoinGeckoError as exc:
        return {"error": "token lookup failed: %s" % exc}
    attrs = (info.get("data") or {}).get("attributes") or {}
    price = attrs.get("price_usd")
    try:
        price = float(price) if price is not None else None
    except (TypeError, ValueError):
        price = None
    if not attrs.get("symbol") or price is None:
        return {"error": "token not found on Solana: %s" % address}

    detail = {
        "captured_at": _now_iso(),
        "mint": address,
        "name": attrs.get("name"),
        "symbol": attrs.get("symbol"),
        "decimals": attrs.get("decimals"),
        "price_usd": price,
        "fdv_usd": float(attrs["fdv_usd"]) if attrs.get("fdv_usd") else None,
        "volume_24h_usd": float((attrs.get("volume_usd") or {}).get("h24") or 0),
        "pool": None,
        "links": {
            "solscan": "https://solscan.io/token/%s" % address,
            "geckoterminal": "https://www.geckoterminal.com/solana/tokens/%s"
            % address,
        },
        "attribution": ATTRIBUTION,
        "disclaimer": DISCLAIMER,
    }

    # Best pool where this token is the base token, by 24h volume.
    try:
        payload = client.token_pools(NETWORK, address)
        rows = [r for r in normalize_pools(payload) if r["mint"] == address]
        if rows:
            best = max(rows, key=lambda r: r["volume_24h_usd"])
            detail["pool"] = rank_rows([best])[0]
    except CoinGeckoError:
        detail["pool_warning"] = "pool stats unavailable right now"
    return detail


def _prices_for(client, mints):
    prices = {}
    for mint in mints:
        detail = fetch_token(client, mint)
        if "error" not in detail:
            prices[mint] = detail["price_usd"]
    return prices


def portfolio_view(client=None, state_path=None):
    """Current portfolio marked to live CoinGecko prices."""
    client = _client(client)
    portfolio = Portfolio.load(state_path)
    prices = _prices_for(client, list(portfolio.positions.keys()))
    view = portfolio.mark_to_market(prices)
    view["captured_at"] = _now_iso()
    view["attribution"] = ATTRIBUTION
    view["disclaimer"] = DISCLAIMER
    return view


def paper_buy(client, address, usd_amount, state_path=None):
    client = _client(client)
    detail = fetch_token(client, address)
    if "error" in detail:
        return detail
    portfolio = Portfolio.load(state_path)
    try:
        trade = portfolio.buy(
            mint=address,
            symbol=detail["symbol"],
            name=detail["name"],
            usd_amount=float(usd_amount),
            price=detail["price_usd"],
        )
    except (PortfolioError, TypeError, ValueError) as exc:
        return {"error": str(exc)}
    portfolio.save(state_path)
    return {"trade": trade, "portfolio": portfolio_view(client, state_path)}


def paper_sell(client, address, usd_amount, state_path=None):
    client = _client(client)
    detail = fetch_token(client, address)
    if "error" in detail:
        return detail
    portfolio = Portfolio.load(state_path)
    amount = "all" if str(usd_amount).lower() == "all" else usd_amount
    try:
        trade = portfolio.sell(
            mint=address,
            usd_amount=amount,
            price=detail["price_usd"],
        )
    except (PortfolioError, TypeError, ValueError) as exc:
        return {"error": str(exc)}
    portfolio.save(state_path)
    return {"trade": trade, "portfolio": portfolio_view(client, state_path)}


def paper_reset(state_path=None):
    portfolio = Portfolio.load(state_path)
    portfolio.reset()
    portfolio.save(state_path)
    return {"reset": True, "cash_usd": portfolio.cash}
