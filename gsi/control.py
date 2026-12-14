"""Reopen a running instance or send a local file-based stop request."""
import argparse
import json
import os
import socket
import urllib.error
import urllib.request
import webbrowser

from .storage import data_dir


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["start", "stop"])
    args = p.parse_args()
    port = int(os.getenv("GSI_PORT", "8765"))
    url = f"http://127.0.0.1:{port}"
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            pass
    except OSError:
        if args.action == "start":
            from .web import main as serve
            serve()
        return
    try:
        with urllib.request.urlopen(url + "/openapi.json", timeout=5) as res:
            if json.load(res)["info"]["title"] != "Game Sentiment Intelligence":
                raise ValueError("Different application")
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit(f"Port {port} is in use. Set GSI_PORT to another number.") from exc
    if args.action == "stop":
        data_dir().mkdir(parents=True, exist_ok=True)
        (data_dir() / "stop.request").touch()
        print("Dashboard stop requested.")
    elif os.getenv("GSI_NO_BROWSER") != "1":
        webbrowser.open(url)


if __name__ == "__main__":
    main()
