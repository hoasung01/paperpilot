"""Build the static PaperPilot demo (demo-dist/index.html).

Embeds the real captured board and paper-trade session from examples/
into the single-page UI and disables trading. The static demo contains
no API key and makes no API calls; run `python -m paperpilot serve`
from the repo for live paper trading.

Usage: python3 build_demo.py
"""

import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))


def main():
    with open(os.path.join(ROOT, "examples", "momentum-board.json"),
              encoding="utf-8") as handle:
        board = json.load(handle)
    with open(os.path.join(ROOT, "examples", "paper-trade-session.json"),
              encoding="utf-8") as handle:
        session = json.load(handle)
    portfolio = session["steps"][-1]["result"]

    demo = {
        "captured_label": board["captured_at"].replace("T", " ").replace(
            "Z", " UTC"),
        "board": board,
        "portfolio": portfolio,
    }
    with open(os.path.join(ROOT, "paperpilot", "index.html"),
              encoding="utf-8") as handle:
        html = handle.read()

    inject = (
        "<script>window.PAPERPILOT_DEMO = %s;</script>\n"
        % json.dumps(demo)
    )
    html = html.replace("<script>\n\"use strict\";",
                        inject + "<script>\n\"use strict\";")
    # The demo must not call the API: demo mode already guards every
    # fetch, and the paths are renamed so no live endpoint remains.
    html = html.replace("/api/", "/demo-disabled/")

    out = os.path.join(ROOT, "demo-dist", "index.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as handle:
        handle.write(html)
    print("wrote %s (%d bytes)" % (out, len(html.encode("utf-8"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
