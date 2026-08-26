#!/bin/zsh
set -euo pipefail

script_dir="${0:A:h}"
project_dir="${script_dir:h}"
cache_dir="${project_dir}/.uv-cache"
pyinstaller_cache_dir="${project_dir}/.pyinstaller-cache"
architecture="$(uname -m)"

cd "${project_dir}"
UV_CACHE_DIR="${cache_dir}" uv sync --no-editable --extra dev --python 3.12
PYINSTALLER_CONFIG_DIR="${pyinstaller_cache_dir}" \
  UV_CACHE_DIR="${cache_dir}" \
  uv run pyinstaller --clean --noconfirm telegram-mcp.spec
codesign --force --sign - dist/telegram-mcp

dist/telegram-mcp --version
mkdir -p release
archive="release/telegram-mcp-macos-${architecture}.zip"
ditto -c -k --sequesterRsrc dist/telegram-mcp "${archive}"

echo "Built ${project_dir}/dist/telegram-mcp"
echo "Archived ${project_dir}/${archive}"
