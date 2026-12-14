"""PaperPilot web server (Python standard library only).

Serves the single-page UI and a JSON API:
  GET  /                       the PaperPilot page
  GET  /api/board              live momentum board as JSON
  GET  /api/token?address=     token detail as JSON
  GET  /api/portfolio          paper portfolio marked to live prices
  POST /api/buy   {address, usd}
  POST /api/sell  {address, usd}   (usd may be "all")
  POST /api/reset

All CoinGecko calls happen server-side; the browser never sees the key.
Paper trades only touch the local state file — no wallet, no chain.
"""

import json
import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .board import (
    fetch_board,
    fetch_token,
    paper_buy,
    paper_reset,
    paper_sell,
    portfolio_view,
)
from .coingecko import CoinGeckoClient, CoinGeckoError


def _load_index():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "index.html")
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the console quiet
        pass

    def _send(self, status, body, content_type):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, result):
        status = 200 if "error" not in result else 400
        self._send(status, json.dumps(result), "application/json")

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        try:
            if parsed.path == "/":
                self._send(200, _load_index(), "text/html; charset=utf-8")
            elif parsed.path == "/api/board":
                self._send_json(fetch_board())
            elif parsed.path == "/api/token":
                query = urllib.parse.parse_qs(parsed.query)
                address = (query.get("address") or [""])[0]
                self._send_json(fetch_token(CoinGeckoClient(), address))
            elif parsed.path == "/api/portfolio":
                self._send_json(portfolio_view())
            else:
                self._send(404, "Not found", "text/plain; charset=utf-8")
        except CoinGeckoError as exc:
            self._send_json({"error": str(exc)})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self._send_json({"error": "invalid JSON body"})
            return
        try:
            if parsed.path == "/api/buy":
                self._send_json(
                    paper_buy(
                        CoinGeckoClient(),
                        body.get("address", ""),
                        body.get("usd"),
                    )
                )
            elif parsed.path == "/api/sell":
                self._send_json(
                    paper_sell(
                        CoinGeckoClient(),
                        body.get("address", ""),
                        body.get("usd"),
                    )
                )
            elif parsed.path == "/api/reset":
                self._send_json(paper_reset())
            else:
                self._send(404, "Not found", "text/plain; charset=utf-8")
        except CoinGeckoError as exc:
            self._send_json({"error": str(exc)})


def serve(port=8000):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("PaperPilot running at http://127.0.0.1:%d/" % port)
    print("Paper trading only — no real money. Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0
