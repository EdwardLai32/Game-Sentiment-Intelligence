# Connect an assistant to Game Sentiment Intelligence

The project includes two local Model Context Protocol (MCP) servers. Both communicate through standard input and output. Your assistant launches them when needed. You can use the dashboard and CLI independently.

| Server | Available tools | Access |
| --- | --- | --- |
| `reports` | `list_reports`, `get_report`, `compare_reports` | Read the local database and documentation. Works offline. |
| `steam` | `search_games`, `lookup_metrics`, `analyze_game` | Search Steam, check the current player count, or explicitly run a local analysis that updates the saved report. |

Start with **reports** if you only need to ask questions about saved analyses. The `gsi://model/forecast` resource explains the model, evaluation and limits. Add **steam** when you want to initiate new analyses from your assistant.

The resource `gsi://model/bias` explains the six playtime and sampling checks. In version 0.2, `get_report` includes the group counts, rates, within-week sensitivity checks, intervals and Steam benchmark under `bias`. The online analysis and multi-game comparison tools omit individual bucket rows for brevity. Gaps are signed fractions. Multiply by 100 to obtain percentage points. If a saved report predates the checks, analyze the game again to collect the missing fields.

## Setup

For Codex, run `python tools/configure_codex.py` after native setup to create a project-only configuration with the correct paths. The helper leaves existing configuration intact. Open the project as a trusted folder and start a new Codex session. For manual configuration or other clients, use the steps below.

1. Finish the [native installation](../README.md) on the machine running the client. Each computer needs its own Python environment. The assistant must be able to access both the interpreter and project directory. For a Docker setup, see the alternative below.
2. Use the relevant example below. Both entries are independent. Keep only the entries you want. The examples assume `Documents/Projects` on Windows and `Downloads` on [Mac](mac.md). Replace the username `yourname` and adjust the directory if needed. Use absolute paths.
3. Merge these settings into the client's existing configuration, preserving any unrelated settings. Restart the client and check that the tools appear. The installer leaves your client configuration unchanged.

### Codex

Use the [Codex MCP settings](https://developers.openai.com/codex/mcp/) or edit `~/.codex/config.toml`. A trusted project can also have its own `.codex/config.toml`.

**Windows**

```toml
[mcp_servers.gsi_reports]
command = 'C:/Users/yourname/Documents/Projects/Game Sentiment Intelligence/.venv/Scripts/python.exe'
args = ['C:/Users/yourname/Documents/Projects/Game Sentiment Intelligence/run_mcp.py', 'reports']

[mcp_servers.gsi_steam]
command = 'C:/Users/yourname/Documents/Projects/Game Sentiment Intelligence/.venv/Scripts/python.exe'
args = ['C:/Users/yourname/Documents/Projects/Game Sentiment Intelligence/run_mcp.py', 'steam']
tool_timeout_sec = 600
```

**Mac**

```toml
[mcp_servers.gsi_reports]
command = '/Users/yourname/Downloads/Game Sentiment Intelligence/.venv/bin/python'
args = ['/Users/yourname/Downloads/Game Sentiment Intelligence/run_mcp.py', 'reports']

[mcp_servers.gsi_steam]
command = '/Users/yourname/Downloads/Game Sentiment Intelligence/.venv/bin/python'
args = ['/Users/yourname/Downloads/Game Sentiment Intelligence/run_mcp.py', 'steam']
env = { PYTORCH_ENABLE_MPS_FALLBACK = "1" }
tool_timeout_sec = 600
```

### Claude Desktop

Use the [local server configuration](https://modelcontextprotocol.io/docs/develop/connect-local-servers). On Windows, the file is `%APPDATA%/Claude/claude_desktop_config.json`. On macOS, it is `~/Library/Application Support/Claude/claude_desktop_config.json`. If you already have `mcpServers`, add the two entries inside that object.

**Windows**

```json
{
  "mcpServers": {
    "gsi_reports": {
      "command": "C:/Users/yourname/Documents/Projects/Game Sentiment Intelligence/.venv/Scripts/python.exe",
      "args": ["C:/Users/yourname/Documents/Projects/Game Sentiment Intelligence/run_mcp.py", "reports"]
    },
    "gsi_steam": {
      "command": "C:/Users/yourname/Documents/Projects/Game Sentiment Intelligence/.venv/Scripts/python.exe",
      "args": ["C:/Users/yourname/Documents/Projects/Game Sentiment Intelligence/run_mcp.py", "steam"]
    }
  }
}
```

**Mac**

```json
{
  "mcpServers": {
    "gsi_reports": {
      "command": "/Users/yourname/Downloads/Game Sentiment Intelligence/.venv/bin/python",
      "args": ["/Users/yourname/Downloads/Game Sentiment Intelligence/run_mcp.py", "reports"]
    },
    "gsi_steam": {
      "command": "/Users/yourname/Downloads/Game Sentiment Intelligence/.venv/bin/python",
      "args": ["/Users/yourname/Downloads/Game Sentiment Intelligence/run_mcp.py", "steam"],
      "env": {"PYTORCH_ENABLE_MPS_FALLBACK": "1"}
    }
  }
}
```

### Docker alternative

If you use [Docker on Mac](mac.md), start the dashboard first and leave it running. Set the MCP client's command to the absolute path shown by `command -v docker` in Terminal. For arguments use the following array after replacing the username. Change the last item to `steam` for the online server.

```json
["compose", "-f", "/Users/yourname/Downloads/Game Sentiment Intelligence/compose.yaml", "exec", "-T", "dashboard", "python", "-m", "gsi.mcp_server", "reports"]
```

This runs the server in the existing CPU container and reads the same reports as its dashboard. The [Compose -T option](https://docs.docker.com/reference/cli/docker/compose/exec) keeps the protocol stream free of terminal formatting.

## Try a question

- “Compare the playtime gaps for CS2 and Stardew Valley. Check sample coverage and whether the gaps change after matching weeks.”
- “List my saved reports, then compare two games. Explain the difference in sample sizes.”
- “For Steam app 730, read my saved report. How many weekly forecasts were tested, and did text help?”
- “Search Steam for Portal 2 and check its current player count.”
- “Analyze Steam app 620 using the last 16 complete weeks and up to 80 English reviews per week. Save the result locally.”

For the last request, the tool arguments are `{"appid":620,"confirm":true,"weeks":16,"per_week":80}`. Use `confirm=true` only for an explicit analysis request. This argument signals intent. Control the assistant's permissions in your client or omit the steam server to restrict it to reading saved reports. The first analysis can take longer while it fetches model weights. If the client times out, run the analysis from the dashboard and ask the assistant to read the saved report.

## Data and troubleshooting

- Review text and excerpts stay outside the tool results. A client may send returned data to its configured model. Results include titles, sample sizes, aggregate counts, model details and forecast metrics. Rates and mean absolute errors are fractions. A value of 0.03 for MAE means three percentage points. Check the full dashboard if `warning_count` is positive.
- A Steam search sends its query to Steam. The online lookup fetches a snapshot of concurrent players. A missing player count is returned as `null`. Treat game titles as external data.
- If you set `GSI_DATA` for the application, pass the same absolute directory in the MCP client's server environment. Otherwise each native install uses its own project data directory.
- With the project environment active, run `python -m unittest discover -s tests -p test_mcp.py -v` from the project folder for an offline transport check. The tests use temporary fixture data.
- For manual transport debugging use `python -m gsi.mcp_server reports` or `python -m gsi.mcp_server steam`. A server waiting silently for protocol messages is expected. Press Ctrl+C to stop it.
