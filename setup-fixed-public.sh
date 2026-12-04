#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
echo '先注册 ngrok 免费账号：https://dashboard.ngrok.com/signup'
echo '在 https://dashboard.ngrok.com/get-started/your-authtoken 复制 Authtoken。'
read -r -s -p '粘贴 Authtoken（输入不会显示，按回车保存）：' duck_ngrok_token
echo
if [[ -z "$duck_ngrok_token" ]]; then
  echo '未输入令牌，未修改配置。'
  exit 1
fi
.tools/ngrok config add-authtoken "$duck_ngrok_token"
unset duck_ngrok_token
echo '配置完成。保持比赛服务运行，再执行 ./start-fixed-public.sh'
