# 云端部署记录

部署日期：2026-12-01。SSH：`ssh -p 30516 root@183.147.142.40`。

- 应用：`/root/duck-race`，运行环境：`/root/microduck-race-runtime`。
- Python：独立虚拟环境 `/root/duck-race/.venv`，复用服务器已有 Python 3.12.16。
- 已迁移历史纪录数据库的 SQLite 一致性快照、上传模型文件和比赛结果；在线玩家会话不迁移。
- 仅安装 CPU 推理与 MuJoCo 依赖，没有安装训练用 CUDA/PyTorch。
- BAM 包复制自本机已验证环境；模型/机器人资源与 infer_policy.py 版本一致。
- 服务监听 `0.0.0.0:8000`，独立 Supervisor 守护，日志自动轮转。
- 新建 `/root/bootstrap.sh` 调用启动脚本，供平台下次开机时执行；未实际重启整台容器验证开机流程。

登录云服务器后：

```bash
# 启动守护服务
bash /root/duck-race/deploy/cloud-start.sh
# 状态
supervisorctl -c /root/duck-race/deploy/cloud-supervisord.conf status
# 重启比赛（清空房间会话，保留历史纪录）
supervisorctl -c /root/duck-race/deploy/cloud-supervisord.conf restart duck-race
# 停止比赛
supervisorctl -c /root/duck-race/deploy/cloud-supervisord.conf stop duck-race
# 日志
tail -n 80 /root/duck-race/data/cloud-server.log
```

## 公网入口待配置

公网 `183.147.142.40:8000` 测试超时。SSH 的 30516 仅映射 SSH 服务。
平台为算力自由，官方端口说明：https://www.gpufree.cn/docs/guide/instance/open_port.html

在平台实例关机后，进入“更多 → 开放端口”，设置 8000；再次开机后从“自定义端口”复制平台分配的公网地址。每个容器最多三个开放端口，需平台个人认证。不要覆盖现有端口配置。拿到分配地址后还需验证网页与 WebSocket。

临时本机预览可以通过 SSH 转发，不等于开放公网：

```bash
ssh -p 30516 -N -L 18000:127.0.0.1:8000 root@183.147.142.40
```

浏览器访问 `http://127.0.0.1:18000`。不需要本地比赛服务运行。


## 新服务器：2026-12-02 / SSH 31165

- SSH：`ssh -p 31165 root@183.147.142.40`；子账号 duck01～duck05 的密码保存在本机私有文件 `/home/zy/.codex/private/microduck-183.147.142.40-31165/账号登录信息.txt`，不要上传到仓库。
- Clash/Mihomo：`/root/clashctl`，代理仅监听 `127.0.0.1:7890`，控制 API 仅监听 `127.0.0.1:9090`。root 和五个子账号登录自动启用同一代理。
- 每人独立项目和 Python 3.12 虚拟环境：`/home/duckNN/microduck_rl`，链接至 `/root/gpufree-data/users/duckNN/microduck_rl`。训练依赖尚未安装，各账号执行 `cd ~/microduck_rl && uv sync --locked --python 3.12`。
- 网页源码和独立 CPU 环境：`/root/duck-race`；机器人资源/BAM/官方模型：`/root/microduck-race-runtime`。网页数据：`/root/gpufree-data/duck-race/data`，通过符号链接仍可从 `/root/duck-race/data` 访问。
- `/root/bootstrap.sh` 已接入平台开机钩子，调用两个独立 Supervisor。启动脚本重复执行成功，未实际重启实例。
- 已通过 15 项 Python 测试，包括两份真实 ONNX 策略独立控制、状态、重置和浏览器协议一致性；网页已验证加入、官方模型加载和 WebSocket 通信。测试未产生历史完赛纪录。
- **旧数据迁移待完成**：旧 SSH 30516 在部署时拒绝连接，当前新站历史纪录为空。未将本机较早副本冒充旧服务器完整数据。旧实例恢复后应先对 SQLite 做一致性备份，再迁移上传模型和 results。

本机或其他电脑使用 SSH 转发访问（端口 18000 空闲时）：

```bash
ssh -p 31165 -N -L 18000:127.0.0.1:8000 duck01@183.147.142.40
```

浏览器访问 `http://127.0.0.1:18000`。每位用户可使用自己的 SSH 账号。公网入口需使用平台实际分配的端口映射地址；SSH 31165 不能作为网页端口。


## 8000 公网入口重新部署（2026-12-02）

公网入口：https://6hgtg101-0g57w2s3-8000.zj02restapi.gpufree.cn:8443/

已备份服务器原代码、更新本机网页源文件并通过独立 Supervisor 重启，保持 0.0.0.0:8000 监听。现有 deploy 启动配置、虚拟环境和 data 目录保留。服务器代码备份：`/root/.microduck-admin/backups/duck-race-before-public-redeploy.tar.gz`。

已从本机经公网验证：首页、app.js、模型几何资源、api/state 均返回 200；带公网 Origin 的 WSS packed-v2 握手及消息接收成功；加入房间、加载官方 ONNX 并初始化仿真成功，随后退出测试玩家，未生成完赛纪录。

本机代理的 fake-IP DNS 路径访问该域名曾超时；指定当时真实地址 183.147.142.40 并正常校验域名 TLS 证书后测试通过。内置浏览器的普通访问仍失败；若浏览器打不开，可将 gpufree.cn 加入本地代理的直连规则后重试。不要将当时 IP 当作永久解析配置。

旧服务器历史纪录、结果和上传模型的迁移尚未完成。


## 本机 Ninja 公网访问修复（2026-12-02）

通过 NinjaDesktop 本机 9190 管理 API 修改并保存合并覆写，将 `DOMAIN-SUFFIX,gpufree.cn,DIRECT` 放在规则首位，保留原有 FileZilla、旧域名、服务器 IP 直连和 MATCH,GLOBAL 规则。原配置备份在本机私有目录 `/home/zy/.codex/private/microduck-183.147.142.40-31165/ninja-merge-before-public-fix.json`。

已确认内核运行规则包含该直连规则，普通域名 HTTPS 请求返回 200，内置浏览器实际打开公网页面成功并显示网络 28 ms，实时连接恢复。没有修改系统 hosts，也没有固定域名 IP。服务器 nvidia-smi 实测 RTX 4090 / 24564 MiB；网页仿真仍为 CPU 推理。


## 新服务器：2026-12-03 / SSH 31067

公网：https://m3ymsdxs-bxrvrhzk-8000.zj02restapi.gpufree.cn:8443/
SSH：`ssh -p 31067 root@183.147.142.40`。Ubuntu 20.04，RTX 4090 / 24564 MiB，CPU 配额 14 核。

已部署当前本地 Duck Race 源码至 `/root/duck-race`，机器人运行资源至 `/root/microduck-race-runtime`，独立 Python 3.12.16 环境使用 CPU ONNX Runtime 和 MuJoCo。数据目录 `/root/gpufree-data/duck-race/data`，通过 `/root/duck-race/data` 软链接访问。

服务通过 `/root/duck-race/deploy/cloud-supervisord.conf` 守护，监听 0.0.0.0:8000。`/root/bootstrap.sh` 接入平台启动流程，重复执行启动脚本正常；未实际重启整台实例。

验证：15 项 Python 测试全部通过，包括两个真实模型独立控制、重置及浏览器协议；公网 HTTPS 首页、资源、状态均 200，带公网 Origin 的 WSS packed-v2 正常，官方 ONNX 仿真初始化成功，测试玩家已退出。内置浏览器打开操作超时，未完成视觉验收；上述公网端到端接口检查成功。

旧服务器 31165 连接被关闭，历史数据迁移仍待完成。本次仅部署竞速服务，没有重建训练子账号和 Clash。
