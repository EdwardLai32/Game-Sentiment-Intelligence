#!/bin/bash
# Native Apple Silicon launcher. Keep the environment and any bundled uv here.
set -euo pipefail
cd "$(dirname "$0")"

if [[ "$(uname -s)" != Darwin ]]; then
  echo "This launcher is for macOS. See README.md for Windows or Docker." >&2
  exit 1
fi
if [[ "$(uname -m)" != arm64 ]]; then
  if [[ "$(/usr/sbin/sysctl -in sysctl.proc_translated 2>/dev/null || true)" == 1 ]]; then
    exec /usr/bin/arch -arm64 /bin/bash ./Mac.command
  fi
  echo "For Intel Macs, use the Docker instructions in docs/mac.md." >&2
  exit 1
fi

# Pin both the release and the checksum. Never execute a remote installer.
bootstrap_uv() {
  local version=0.11.10
  local archive=uv-aarch64-apple-darwin.tar.gz
  local sha=e93d6af7dfff7071edd16342ba9eeccfc28d8a7deaa5707efeecf63a63a74453
  echo "Getting the Apple Silicon build of uv $version..."
  mkdir -p .tools
  staging="$(mktemp -d .tools/uv-download.XXXXXXXX)"
  trap 'rm -f "$staging/uv.tar.gz" "$staging/uv"; rmdir "$staging"' EXIT
  /usr/bin/curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 \
    "https://github.com/astral-sh/uv/releases/download/$version/$archive" \
    -o "$staging/uv.tar.gz"
  echo "$sha  $staging/uv.tar.gz" | /usr/bin/shasum -a 256 --check -
  /usr/bin/tar -xOf "$staging/uv.tar.gz" uv-aarch64-apple-darwin/uv > "$staging/uv"
  chmod 755 "$staging/uv"
  mv "$staging/uv" .tools/uv
  rm -f "$staging/uv.tar.gz"
  rmdir "$staging"
  trap - EXIT
}

if [[ -x .tools/uv ]]; then
  uv_bin="$PWD/.tools/uv"
elif command -v uv >/dev/null 2>&1; then
  uv_bin="$(command -v uv)"
else
  bootstrap_uv
  uv_bin="$PWD/.tools/uv"
fi

export UV_PYTHON_INSTALL_DIR="$PWD/.tools/python"
export PYTORCH_ENABLE_MPS_FALLBACK=1
python_bin="$PWD/.venv/bin/python"
if [[ ! -x "$python_bin" ]]; then
  if [[ -e .venv ]]; then
    echo "An incompatible .venv exists. Move it aside and run Mac.command again." >&2
    exit 1
  fi
  echo "Preparing Python 3.11 in the project folder..."
  "$uv_bin" venv --managed-python --python 3.11 .venv
fi

echo "Checking PyTorch and project dependencies..."
"$uv_bin" pip install --python "$python_bin" 'torch==2.9.1'
"$uv_bin" pip install --python "$python_bin" -r requirements.txt
echo "Starting Game Sentiment Intelligence. Press Control-C here to stop."
exec "$python_bin" -m gsi.web
