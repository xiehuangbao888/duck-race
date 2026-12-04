#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
runtime_dir="${MICRODUCK_RUNTIME:-$HOME/microduck_rl}"
runtime_python="$runtime_dir/.venv/bin/python"
if [[ ! -x "$runtime_python" ]]; then
  echo "未找到已安装的 Microduck RL 环境：$runtime_python"
  echo '请先配置 microduck_rl，并通过 MICRODUCK_RUNTIME 指定路径。'
  exit 1
fi
uv venv --allow-existing --python "$runtime_python" .venv
uv pip install --python .venv/bin/python -r requirements.txt
runtime_packages="$("$runtime_python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
local_packages="$(.venv/bin/python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
printf '%s\n' "$runtime_packages" > "$local_packages/microduck-runtime.pth"
echo '配置完成，运行 ./start.sh'
