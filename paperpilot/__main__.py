"""PaperPilot command line.

Commands:
  python -m paperpilot ping
      Verify CoinGecko API access.
  python -m paperpilot board
      Print the live momentum board as JSON.
  python -m paperpilot token <solana-token-address>
      Print token detail as JSON.
  python -m paperpilot buy <solana-token-address> <usd>
      Paper-buy that many virtual dollars at the live price.
  python -m paperpilot sell <solana-token-address> <usd|all>
      Paper-sell at the live price.
  python -m paperpilot portfolio
      Print the paper portfolio marked to live prices.
  python -m paperpilot reset
      Reset the paper portfolio to $10,000 virtual cash.
  python -m paperpilot serve [--port 8000]
      Run the web UI on http://127.0.0.1:8000/.

The CoinGecko key comes from COINGECKO_API_KEY in the environment or in
a .env file at the project root. On the author's machine the helper
transport can be used instead: PAPERPILOT_TRANSPORT=helper.
Portfolio state lives in ./paperpilot-state.json (PAPERPILOT_STATE).
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from paperpilot.board import (
    fetch_board,
    fetch_token,
    paper_buy,
    paper_reset,
    paper_sell,
    portfolio_view,
)
from paperpilot.coingecko import CoinGeckoClient, CoinGeckoError
from paperpilot.server import serve


def load_dotenv(path):
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


def _print(result):
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if "error" not in result else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_dotenv(os.path.join(root, ".env"))
    parser = argparse.ArgumentParser(prog="paperpilot")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ping", help="verify CoinGecko API access")
    sub.add_parser("board", help="print the live momentum board")
    token_parser = sub.add_parser("token", help="token detail")
    token_parser.add_argument("address")
    buy_parser = sub.add_parser("buy", help="paper-buy at the live price")
    buy_parser.add_argument("address")
    buy_parser.add_argument("usd", type=float)
    sell_parser = sub.add_parser("sell", help="paper-sell at the live price")
    sell_parser.add_argument("address")
    sell_parser.add_argument("usd", help="USD amount, or 'all'")
    sub.add_parser("portfolio", help="paper portfolio at live prices")
    sub.add_parser("reset", help="reset to $10,000 virtual cash")
    serve_parser = sub.add_parser("serve", help="run the web UI")
    serve_parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    try:
        if args.command == "ping":
            return _print(CoinGeckoClient().ping())
        if args.command == "board":
            return _print(fetch_board())
        if args.command == "token":
            return _print(fetch_token(CoinGeckoClient(), args.address))
        if args.command == "buy":
            return _print(paper_buy(CoinGeckoClient(), args.address, args.usd))
        if args.command == "sell":
            return _print(paper_sell(CoinGeckoClient(), args.address, args.usd))
        if args.command == "portfolio":
            return _print(portfolio_view())
        if args.command == "reset":
            return _print(paper_reset())
        if args.command == "serve":
            return serve(args.port)
    except CoinGeckoError as exc:
        return _print({"error": str(exc)})
    return 2


if __name__ == "__main__":
    sys.exit(main())
