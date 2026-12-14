# Run Game Sentiment Intelligence on a Mac

## Transfer your project

1. On Windows, copy `dist\Game-Sentiment-Intelligence.zip` to the Mac using a USB drive or private file transfer.
2. Put the ZIP in Downloads on the Mac and double-click it in Finder. Move the extracted **Game Sentiment Intelligence** folder to its permanent location before setup. The commands below assume it stays in Downloads.
3. Use the native launcher for Apple Silicon. Choose Docker for Intel Macs or for a self-contained CPU environment.

The ZIP contains editable source and the fixed pilot inputs. Windows virtual environments and CUDA packages are machine-specific and stay behind. Each Mac downloads its own dependencies and model weights.

**To bring the saved dashboards too**, transfer `dist\Game-Sentiment-Intelligence-private.zip` instead. This archive includes a consistent SQLite snapshot of the native app with short public review excerpts. Extract it into a fresh directory. Keep it private. After more analyses on Windows, rebuild this version from the project folder with `.venv\Scripts\python.exe tools\package.py --include-history`. The two computers then maintain independent copies. The Docker fallback uses its own empty named volume.

## Apple Silicon

Use a current macOS release, preferably macOS 14 or later. Open **Mac.command** in Finder or run these commands from Terminal after reviewing the script.

```bash
cd "$HOME/Downloads/Game Sentiment Intelligence"
chmod +x Mac.command
/bin/bash ./Mac.command
```

Leave Terminal open. The launcher checks for [uv](https://docs.astral.sh/uv/getting-started/installation/). If missing, it downloads [uv 0.11.10](https://github.com/astral-sh/uv/releases/tag/0.11.10) into `.tools` and verifies the archive against its pinned SHA-256. It sets up Python 3.11, [PyTorch 2.9.1](https://pytorch.org/get-started/previous-versions/#v291) and the project dependencies in the project folder. The first analysis downloads the model. Steam queries require an internet connection.

Open [the dashboard](http://127.0.0.1:8765) if the browser did not open automatically. PyTorch chooses [Metal Performance Shaders](https://developer.apple.com/metal/pytorch/) on a compatible Mac. Look for **Apple GPU · MPS** in a fresh analysis. Unsupported operations can use the CPU. To stop the dashboard, press **Control-C** in Terminal. For a CPU-only retry, run `GSI_DEVICE=cpu /bin/bash ./Mac.command`.

To edit the project, open the extracted folder in your editor and select `.venv/bin/python` as your interpreter. After a code change, restart the launcher. Run the tests with `.venv/bin/python -m pytest -q`.

## Docker on Intel or Apple Silicon

Install [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/), start it, and run the following in Terminal.

```bash
cd "$HOME/Downloads/Game Sentiment Intelligence"
docker compose up --build
```

Open [the dashboard](http://127.0.0.1:8765) manually. The Docker image runs CPU inference on Linux amd64 and arm64. It publishes the dashboard only on your computer. Named volumes keep reports and model weights separate from native launches. Stop with **Control-C**. Use the same command after editing the source to rebuild. Run one dashboard at a time so port 8765 stays available.
