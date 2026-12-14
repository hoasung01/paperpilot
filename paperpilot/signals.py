"""Momentum signal scoring for PaperPilot.

Every number here comes from a CoinGecko onchain pool record. The score
is deterministic and fully documented so a beginner can see *why* a token
ranks where it does — it is a momentum gauge, not a prediction and not
financial advice.

Score components (100 points total):

- Buy pressure, last hour (30 pts): buys / (buys + sells). An even split
  earns 15; all buys earns 30. Falls back to the 24h window when the
  last hour has no trades.
- Volume / liquidity, 24h (25 pts): 24h volume divided by pool reserve.
  A ratio of 2.0 or more earns the full 25. High turnover relative to
  depth means the pool is actively traded, not parked.
- Unique traders, 24h (20 pts): log scale, 10,000+ traders earns 20.
  Breadth of participation, so one whale cannot fake momentum cheaply.
- Price momentum, last hour (15 pts): 1h price change clamped to
  [-20%, +20%], mapped linearly. Flat earns 7.5.
- Liquidity depth (10 pts): log scale on pool reserve, $1M+ earns 10.

Hard rules (caps applied after the components):

- Reserve under $1,000: score capped at 20 ("thin liquidity"). A pool
  that shallow can be moved by a single small trade.
- Reserve under $10,000: score capped at 45.
- Pool younger than 1 hour: score capped at 60 ("brand-new pool") —
  there is not enough history to trust the signal yet.
- No trades at all in 24h: score capped at 10.
"""

import math
from datetime import datetime, timezone

NETWORK = "solana"


def _f(value, default=0.0):
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_time(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
    except (TypeError, ValueError):
        return None


def normalize_pool(pool, included_by_id, now=None):
    """Turn one CoinGecko pool record into a flat PaperPilot row."""
    now = now or datetime.now(timezone.utc)
    attrs = pool.get("attributes") or {}
    rels = pool.get("relationships") or {}

    def token_of(role):
        ref = (rels.get(role) or {}).get("data") or {}
        record = included_by_id.get(ref.get("id")) or {}
        return record.get("attributes") or {}

    base = token_of("base_token")
    quote = token_of("quote_token")
    dex_ref = (rels.get("dex") or {}).get("data") or {}

    tx = attrs.get("transactions") or {}
    vol = attrs.get("volume_usd") or {}
    change = attrs.get("price_change_percentage") or {}
    created = _parse_time(attrs.get("pool_created_at"))
    age_hours = None
    if created is not None:
        age_hours = max(0.0, (now - created).total_seconds() / 3600.0)

    return {
        "pool_address": attrs.get("address"),
        "pool_name": attrs.get("name"),
        "dex": dex_ref.get("id"),
        "mint": base.get("address"),
        "name": base.get("name"),
        "symbol": base.get("symbol"),
        "quote_symbol": quote.get("symbol"),
        "price_usd": _f(attrs.get("base_token_price_usd")),
        "fdv_usd": _f(attrs.get("fdv_usd")) or None,
        "liquidity_usd": _f(attrs.get("reserve_in_usd")),
        "volume_24h_usd": _f(vol.get("h24")),
        "volume_1h_usd": _f(vol.get("h1")),
        "price_change_1h_pct": _f(change.get("h1")),
        "price_change_24h_pct": _f(change.get("h24")),
        "buys_1h": int((tx.get("h1") or {}).get("buys") or 0),
        "sells_1h": int((tx.get("h1") or {}).get("sells") or 0),
        "buys_24h": int((tx.get("h24") or {}).get("buys") or 0),
        "sells_24h": int((tx.get("h24") or {}).get("sells") or 0),
        "unique_traders_24h": int(
            (tx.get("h24") or {}).get("unique_traders") or 0
        ),
        "pool_created_at": attrs.get("pool_created_at"),
        "pool_age_hours": age_hours,
    }


def normalize_pools(payload, now=None):
    """Normalize a CoinGecko pool-list payload into flat rows."""
    included_by_id = {}
    for record in payload.get("included") or []:
        if record.get("id"):
            included_by_id[record["id"]] = record
    rows = []
    for pool in payload.get("data") or []:
        row = normalize_pool(pool, included_by_id, now=now)
        if row["mint"] and row["price_usd"] > 0:
            rows.append(row)
    return rows


def score_row(row):
    """Score one normalized row. Returns (score 0-100, reasons, flags)."""
    reasons = []
    flags = []

    # Buy pressure (30): last hour, falling back to 24h.
    buys, sells = row["buys_1h"], row["sells_1h"]
    window = "last hour"
    if buys + sells == 0:
        buys, sells = row["buys_24h"], row["sells_24h"]
        window = "last 24h"
    if buys + sells > 0:
        pressure = buys / (buys + sells)
        buy_pts = 30.0 * pressure
        reasons.append(
            "Buy pressure %.0f%% in the %s (%d buys vs %d sells)"
            % (pressure * 100, window, buys, sells)
        )
    else:
        buy_pts = 0.0
        reasons.append("No trades recorded in the last 24h")

    # Volume / liquidity (25).
    liquidity = row["liquidity_usd"]
    volume = row["volume_24h_usd"]
    if liquidity > 0:
        ratio = volume / liquidity
        vol_pts = 25.0 * min(ratio, 2.0) / 2.0
        reasons.append(
            "24h volume is %.2fx the pool liquidity" % ratio
        )
    else:
        ratio = 0.0
        vol_pts = 0.0
        reasons.append("No measurable pool liquidity")

    # Unique traders (20), log scale.
    traders = row["unique_traders_24h"]
    trader_pts = 20.0 * min(1.0, math.log10(1 + traders) / 4.0)
    reasons.append("%s unique traders in 24h" % format(traders, ","))

    # Price momentum, 1h (15), clamped to +/-20%.
    change_1h = row["price_change_1h_pct"]
    clamped = max(-20.0, min(20.0, change_1h))
    momentum_pts = 15.0 * (clamped + 20.0) / 40.0
    reasons.append("Price %+.1f%% in the last hour" % change_1h)

    # Liquidity depth (10), log scale.
    depth_pts = 10.0 * min(1.0, math.log10(1 + liquidity) / 6.0)
    reasons.append("Pool liquidity $%s" % format(round(liquidity), ","))

    score = buy_pts + vol_pts + trader_pts + momentum_pts + depth_pts

    # Hard rules.
    if liquidity < 1000:
        if score > 20:
            score = 20.0
        flags.append("thin liquidity — score capped at 20")
    elif liquidity < 10000:
        if score > 45:
            score = 45.0
        flags.append("shallow liquidity — score capped at 45")
    age = row.get("pool_age_hours")
    if age is not None and age < 1.0:
        if score > 60:
            score = 60.0
        flags.append("brand-new pool (<1h old) — score capped at 60")
    if row["buys_24h"] + row["sells_24h"] == 0:
        if score > 10:
            score = 10.0
        flags.append("no trades in 24h — score capped at 10")

    return round(max(0.0, min(100.0, score)), 1), reasons, flags


def rank_rows(rows):
    """Attach score/reasons/flags to each row and sort best first."""
    ranked = []
    for row in rows:
        score, reasons, flags = score_row(row)
        ranked.append(
            dict(row, signal_score=score, reasons=reasons, flags=flags)
        )
    ranked.sort(key=lambda r: r["signal_score"], reverse=True)
    return ranked
