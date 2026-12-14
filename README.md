# PaperPilot — paper-trade Solana momentum with zero risk

A paper-trading terminal for Solana tokens, powered entirely by
CoinGecko onchain data. See which pools have real momentum right now,
then practice trading them with a $10,000 virtual portfolio at live
prices — no wallet, no real money, no risk.

- **Live demo:** https://paperpilot-1f6.pages.dev/ (static demo with real captured data; see `demo-dist/`)
- **Demo video:** https://www.youtube.com/watch?v=4YR2GkJo-6c (Unlisted, 1:41)
- **Repository:** https://github.com/hoasung01/paperpilot

![Momentum board](screenshots/board.png)

## What it does

1. **Momentum board** — live Solana pools (CoinGecko trending + top by
   volume), one row per token, ranked by a transparent 0–100 signal
   score with plain-English reasons for every row.
2. **Paper portfolio** — start with $10,000 virtual cash. Buy or sell
   any Solana token by mint address at the live CoinGecko price.
   Positions show entry price, current price, and P&L in $ and %.
   Full trade history with realized P&L on every sell.
3. **Token detail** — price, FDV, liquidity, volume, buys/sells,
   unique traders, pool age, signal breakdown, and links to Solscan
   and GeckoTerminal.
4. **CLI + web UI** — the same engine behind both.

Paper trading only: no real trades are placed, nothing is signed, and
no fees or slippage are simulated. Not financial advice.

## Quick start

Python 3.10+ standard library only — nothing to install.

```bash
git clone https://github.com/hoasung01/paperpilot.git
cd paperpilot
cp .env.example .env   # then put your CoinGecko API key in .env
python3 -m paperpilot ping        # verify API access
python3 -m paperpilot board       # live momentum board (JSON)
python3 -m paperpilot serve       # web UI at http://127.0.0.1:8000/
```

Paper-trade from the CLI:

```bash
python3 -m paperpilot buy  <mint-address> 500     # buy $500 virtual
python3 -m paperpilot sell <mint-address> 100     # sell $100 virtual
python3 -m paperpilot sell <mint-address> all     # close the position
python3 -m paperpilot portfolio                   # mark to live prices
python3 -m paperpilot reset                       # back to $10,000
```

Portfolio state is stored in `./paperpilot-state.json`
(override with `PAPERPILOT_STATE=/path/to/state.json`).

## Configuration

`.env.example` documents the only setting that matters:

```
COINGECKO_API_KEY=your-key-here
```

The key is read from the environment (or `.env` at the project root)
and is only ever used server-side; the browser never sees it. Never
commit `.env` — it is covered by `.gitignore`.

## How CoinGecko API is used

CoinGecko's onchain API is the source of truth for every number in
PaperPilot — without it there is no product. Endpoints used, all on
the `solana` network:

- `GET /api/v3/onchain/networks/solana/trending_pools` and
  `GET /api/v3/onchain/networks/solana/pools` — the momentum board:
  pool price, FDV, reserve (liquidity), volume by window,
  buys/sells/unique traders by window, price change by window, pool
  creation time, plus base/quote token metadata via `include`.
- `GET /api/v3/onchain/networks/solana/tokens/{address}` — live token
  price used to execute paper buys/sells and to mark positions to
  market, plus name/symbol/FDV for the detail view.
- `GET /api/v3/onchain/networks/solana/tokens/{address}/pools` — the
  token's most-traded pool for detail stats and its signal score.
- `GET /api/v3/ping` — connectivity check.

Every screen and API response is labelled "Data by CoinGecko API".

## How Solana is used

PaperPilot only covers Solana tokens and Solana DEX pools (Raydium,
Orca, Meteora, PumpSwap, … as reported by CoinGecko). Tokens are
identified by their Solana mint address; every token links out to
Solscan and GeckoTerminal for on-chain verification. Trading itself is
simulated — that is the point of the product — so no wallet or signing
is involved, and a beginner can learn how momentum trading feels
before risking anything real.

## The signal score

Deterministic, documented, and shown with reasons on every row — a
momentum gauge, not a prediction:

| Component | Points | How |
|---|---|---|
| Buy pressure (1h) | 30 | buys / (buys + sells); falls back to 24h |
| Volume / liquidity (24h) | 25 | ratio capped at 2.0 |
| Unique traders (24h) | 20 | log scale, full at 10,000 |
| Price momentum (1h) | 15 | change clamped to ±20% |
| Liquidity depth | 10 | log scale, full at $1M |

Hard rules cap the score when the data cannot be trusted: reserve
under $1,000 caps at 20, under $10,000 caps at 45, a pool younger
than 1 hour caps at 60, and no trades in 24h caps at 10. Caps are
always flagged on the row.

## Examples (real captured data)

`examples/momentum-board.json` is a live board snapshot and
`examples/paper-trade-session.json` is a worked session — buy the top
board token and SOL at real prices, mark to market, partial sell with
realized P&L — both captured 2026-12-14 with UTC timestamps. The
static demo in `demo-dist/` embeds exactly that data; rebuild it any
time with `python3 build_demo.py`.

## Tests

```bash
python3 -m unittest discover -s tests
```

26 unit tests cover signal scoring (components, caps, normalization,
ranking) and portfolio math (buy/sell, average entry, partial sell,
realized P&L, insufficient funds, persistence) with mock data.

## Project layout

```
paperpilot/
  coingecko.py   CoinGecko Pro API client (key from env only)
  signals.py     pool normalization + signal scoring
  portfolio.py   paper portfolio math + JSON persistence
  board.py       service layer: board, token detail, paper trades
  server.py      stdlib web server + JSON API
  index.html     single-page UI
  __main__.py    CLI: ping / board / token / buy / sell / portfolio / serve
tests/           unit tests (mock data, no network)
examples/        real captured board + paper-trade session
demo-dist/       static demo built from examples/
screenshots/     board + portfolio views of the demo
build_demo.py    rebuilds demo-dist/ from examples/
```

## Disclaimers

Paper trading only — virtual money, no real trades are placed, no
fees or slippage are simulated, so paper P&L will always look better
than real trading. The signal score describes recent momentum; it
does not predict prices. Not financial advice.

Data by CoinGecko API.
