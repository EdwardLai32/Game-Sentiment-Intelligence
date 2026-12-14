"""Exercise the stdio transport with an isolated database and no network calls."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import AnyUrl

from gsi import ROOT, storage
from gsi.mcp_server import build_server


def fixture(appid):
    private = {"examples": [{"text": "DO_NOT_EXPORT_REVIEW_EXCERPTS"}]}
    summary = {"n": 80, "rate": 0.75, "aspects": {"Performance": 2}, **private}
    return {
        "appid": appid,
        "name": f"Test Game {appid}",
        "analyzed_at": "2026-06-08T00:00:01Z",
        "weekly": [{"start": "2026-06-01", **summary}],
        "summary": summary,
        "bias": {"groups": [{"key": "playtime", "comparison": {"gap": -0.1, **private},
                             "rows": [{"n": 45, **private}], **private}],
                 "benchmark": {"matching": 100, **private}, **private},
        "forecast": {"prediction": 0.75, "history": [{"actual": 0.75, **private}]},
        "ledger": [{"prediction": 0.75, "actual": None, **private}],
        **private,
    }


@asynccontextmanager
async def session(mode, directory):
    # Exercise both launch paths, including a client with an unrelated cwd.
    script = mode == "reports"
    params = StdioServerParameters(
        command=sys.executable,
        args=([str(ROOT / "run_mcp.py")] if script else ["-m", "gsi.mcp_server"]) + [mode],
        cwd=directory if script else ROOT,
        env={"GSI_DATA": directory},
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=20)) as client:
            await client.initialize()
            yield client


class MCPTest(unittest.IsolatedAsyncioTestCase):
    async def test_reports_over_stdio(self):
        with tempfile.TemporaryDirectory(prefix="gsi mcp ") as path:
            with patch.dict(os.environ, {"GSI_DATA": path}):
                storage.save_report(fixture(10))
                storage.save_report(fixture(20))
            async with session("reports", path) as client:
                tools = (await client.list_tools()).tools
                self.assertEqual({t.name for t in tools}, {"list_reports", "get_report", "compare_reports"})
                self.assertTrue(all(t.annotations.readOnlyHint and not t.annotations.openWorldHint for t in tools))
                listed = await client.call_tool("list_reports", {})
                self.assertEqual({r["appid"] for r in listed.structuredContent["reports"]}, {10, 20})
                one = await client.call_tool("get_report", {"appid": 10})
                self.assertFalse(one.isError)
                self.assertEqual(one.structuredContent["summary"]["n"], 80)
                self.assertEqual(one.structuredContent["bias"]["benchmark"]["matching"], 100)
                self.assertEqual(one.structuredContent["bias"]["groups"][0]["rows"][0]["n"], 45)
                self.assertEqual(one.structuredContent["weekly"][0]["rate"], 0.75)
                self.assertNotIn("DO_NOT_EXPORT", one.model_dump_json())
                pair = await client.call_tool("compare_reports", {"appids": [20, 10]})
                self.assertEqual([r["appid"] for r in pair.structuredContent["reports"]], [20, 10])
                group = pair.structuredContent["reports"][0]["bias"]["groups"][0]
                self.assertEqual(group["comparison"]["gap"], -0.1)
                self.assertNotIn("rows", group)
                self.assertNotIn("DO_NOT_EXPORT", pair.model_dump_json())
                missing = await client.call_tool("get_report", {"appid": 999})
                self.assertTrue(missing.isError)
                uri = AnyUrl("gsi://model/forecast")
                self.assertIn(uri, [r.uri for r in (await client.list_resources()).resources])
                notes = await client.read_resource(uri)
                self.assertIn("ridge regression", notes.contents[0].text)
                checks = await client.read_resource(AnyUrl("gsi://model/bias"))
                self.assertIn("Playtime", checks.contents[0].text)

    async def test_steam_discovery_and_refusal_without_confirmation(self):
        with tempfile.TemporaryDirectory() as path:
            async with session("steam", path) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                self.assertEqual(set(tools), {"search_games", "lookup_metrics", "analyze_game"})
                self.assertTrue(tools["lookup_metrics"].annotations.readOnlyHint)
                self.assertFalse(tools["analyze_game"].annotations.readOnlyHint)
                for args in ({"confirm": False}, {"confirm": True, "weeks": 1000}):
                    denied = await client.call_tool("analyze_game", {"appid": 730, **args})
                    self.assertTrue(denied.isError)
                self.assertEqual(list(Path(path).iterdir()), [])

    async def test_confirmed_analysis_uses_local_pipeline(self):
        server = build_server("steam")
        response = subprocess.CompletedProcess([], 0, stdout=json.dumps(fixture(10)))
        with patch("gsi.mcp_server.subprocess.run", return_value=response) as run:
            result = await server.call_tool("analyze_game", {"appid": 10, "confirm": True})
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][-8:], [
                "-m", "gsi", "10", "--weeks", "16", "--cap", "80", "--json",
            ])
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
            self.assertNotIn("DO_NOT_EXPORT", str(result))
