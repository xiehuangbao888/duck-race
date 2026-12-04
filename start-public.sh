#!/usr/bin/env bash
# Keep the race server running separately using ./start.sh.
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x .tools/cloudflared ]]; then
  echo '缺少 .tools/cloudflared，请安装 Cloudflare 官方 cloudflared 到此路径。'
  exit 1
fi
curl --noproxy '*' --fail --silent --show-error --max-time 5 http://127.0.0.1:8000/api/state >/dev/null
echo '临时公网地址将显示在下方；按 Ctrl+C 关闭公网入口，本地比赛服务继续运行。'
exec .tools/cloudflared tunnel --url http://127.0.0.1:8000 --protocol http2 --no-autoupdate
