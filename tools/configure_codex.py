"""Install both MCP servers in this project's local config only."""
from pathlib import Path
import json
import sys

root = Path(__file__).resolve().parents[1]
python = root / (".venv/Scripts/python.exe" if sys.platform == "win32" else ".venv/bin/python")
if not python.exists():
    raise SystemExit("Run the native launcher first.")
config = root / ".codex" / "config.toml"
config.parent.mkdir(exist_ok=True)
if config.exists():
    raise SystemExit("Project config already exists. See docs/mcp.md to merge settings.")
with config.open("x", encoding="utf-8", newline="\n") as out:
    for name in ["reports", "steam"]:
        print(f"[mcp_servers.gsi_{name}]", file=out)
        print("command =", json.dumps(python.as_posix(), ensure_ascii=False), file=out)
        args = [(root / "run_mcp.py").as_posix(),name]
        print("args =", json.dumps(args, ensure_ascii=False), file=out)
        if name == "steam":
            print("tool_timeout_sec = 600", file=out)
            if sys.platform == "darwin":
                print('env = { PYTORCH_ENABLE_MPS_FALLBACK = "1" }',file=out)
        print(file=out)
print(config)
