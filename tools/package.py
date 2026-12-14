"""Build a portable allowlisted source ZIP, optionally with private local history."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "Game Sentiment Intelligence/"
BASE = [".dockerignore", ".gitattributes", ".gitignore", "Dockerfile", "Mac.command",
        "README.md", "Start Windows.cmd", "Stop Windows.cmd", "compose.yaml",
        "requirements.txt", "run_mcp.py", "examples/pilot.json", "docs/dashboard.png",
        "docs/trends.png", "docs/Game-Sentiment-Guide.pdf"]


def add(out, name, data):
    info = ZipInfo(PREFIX + name)
    info.create_system = 3
    info.external_attr = (0o100755 if name == "Mac.command" else 0o100644) << 16
    out.writestr(info, data, compress_type=ZIP_DEFLATED)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--include-history", action="store_true",
                   help="Include a private SQLite snapshot including short review excerpts")
    args = p.parse_args()
    files = [ROOT / name for name in BASE]
    for pattern in ("docs/*.md", "static/*.css", "static/*.js", "static/*.html",
                    "gsi/*.py", "tools/*.py", "tests/test_*.py", "tests/test_*.js"):
        files.extend(sorted(ROOT.glob(pattern)))
    target = ROOT / "dist"
    target.mkdir(exist_ok=True)
    suffix = "-private" if args.include_history else ""
    output = target / ("Game-Sentiment-Intelligence" + suffix + ".zip")
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        arc = Path(tmp) / output.name
        with ZipFile(arc, "w") as archive:
            for file in files:
                if file.is_symlink() or not file.resolve().is_relative_to(ROOT):
                    raise ValueError("Refusing to package a file outside the project")
                add(archive, file.relative_to(ROOT).as_posix(), file.read_bytes())
            if args.include_history:
                sys.path.insert(0, str(ROOT))
                from gsi.storage import data_dir
                db = data_dir() / "game-sentiment.sqlite3"
                if not db.is_file():
                    raise SystemExit("Analyze a game before exporting history.")
                dest = Path(tmp) / db.name
                with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as source:
                    with closing(sqlite3.connect(dest)) as backup:
                        source.backup(backup)
                add(archive, "data/" + db.name, dest.read_bytes())
        with ZipFile(arc) as archive:
            if archive.testzip() is not None:
                raise ValueError("Invalid archive")
        arc.replace(output)
    print(output)


if __name__ == "__main__":
    main()
