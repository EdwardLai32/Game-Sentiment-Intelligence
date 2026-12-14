"""Non-interactive CLI. For the dashboard run python -m gsi.web."""
import argparse
import json
import sys

from .analysis import analyze
from .steam import search

p = argparse.ArgumentParser(description="Analyze Steam review sentiment")
p.add_argument("game", help="Steam App ID, link or quoted game name")
p.add_argument("--weeks", type=int, default=16)
p.add_argument("--cap", type=int, default=80)
p.add_argument("--json", action="store_true", help="Write full report JSON to stdout")
args = p.parse_args()
try:
    games = search(args.game)
    matches = [g for g in games if g["name"].casefold() == args.game.casefold()]
    if len(matches) == 1:
        games = matches
    if len(games) != 1:
        for game in games:
            print(game["appid"], game["name"], file=sys.stderr)
        p.error("Please choose a specific Steam App ID." if games else "No games matched.")
    r = analyze(games[0]["appid"], args.weeks, args.cap,
                progress=lambda m: print(m, file=sys.stderr))
    if not args.json:
        r = {k: r[k] for k in ("name", "summary", "device", "run", "forecast", "bias")}
        r["forecast"].pop("history")
    print(json.dumps(r, indent=2))
except (RuntimeError, ValueError) as exc:
    p.error(str(exc))
