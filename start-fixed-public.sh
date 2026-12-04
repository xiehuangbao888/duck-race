#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
curl --noproxy '*' --fail --silent --show-error --max-time 5 http://127.0.0.1:8000/api/state >/dev/null
echo '使用 ngrok 账号分配的固定网址。免费额度：请以账号后台显示为准。'
echo '按 Ctrl+C 关闭公网入口，本地比赛继续运行。'
exec .tools/ngrok http http://127.0.0.1:8000
