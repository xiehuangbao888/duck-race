# 四元数姿态协议（2026-12-02）

浏览器改为 `/ws?format=packed-v2`。每帧仍为 4 字节小端 JSON 元数据长度 + UTF-8 JSON + little-endian float32 姿态区。元数据新增 `pose_format: xyz-quat-xyzw`，每个部件为位置 xyz 和单位四元数 xyzw 共 7 个数。位置与 v1 完全相同；单位四元数从现有 MuJoCo 行优先 3×3 旋转矩阵转换，转换仅在 `wire.pack_state` 内完成。原始 `state`、MuJoCo、BAM、ONNX 和仿真进程未改动。

保留 `/ws?format=packed-v1` 的 12 数矩阵格式及无 format 的 JSON 格式，新旧客户端可同时在线。浏览器 Worker 对 v2 直接转移 Float32 姿态缓冲区，不再逐部件建立矩阵和转换四元数。入口、Worker 和依赖使用新版本查询参数避免混用缓存。

## 验证

- 本地 15 项 Python 测试通过；Worker 真线程及缓冲区转移、LOD、网络、运动插值、上传测试通过。
- 516 组零旋转、半周旋转和随机旋转经 Python 编码、JS 解码、Three.js 对照验证；四元数单位化、xyz 顺序、xyzw 顺序、符号等价与旧格式兼容通过。
- 官方 velstand 和 plus30_block4 各使用两份独立仿真重放同一段 200 步指令，涵盖前进、后退、转向。每步导出的所有状态逐项完全相等；额外深拷贝验证编码不修改仿真状态。总计比较 28000 个部件姿态。独立数据与生产房间、历史纪录隔离。
- 对六位小数旋转矩阵转换及重建的最大元素误差：官方 1.576e-6，自训 1.376e-6；位置在新旧 float32 协议中逐项相等。误差属于旋转表示及浮点转换，不反馈策略或碰撞。
- 三鸭完整包平均：官方 10711 -> 6541 字节（减少 38.93%），自训 10724 -> 6554 字节（减少 38.89%）。这不是视频压缩率，HTTP/WS/TLS 头未计入。
- 本机三鸭每次编码平均：v1 0.213–0.297 ms，v2 0.336–0.472 ms；序列化略多做 CPU 转换，以减少网络和浏览器计算。
- 云端公网烟测：JSON、v1、v2 均能接收 70 部件状态并响应心跳。单鸭 4118 -> 2748 字节（元数据占比更大，减少约 33.3%）。浏览器显示正常、无控制台错误。测试玩家已清理，未写入比赛成绩。

复现 A/B：

```bash
.venv/bin/python benchmarks/pose_protocol.py --runtime /path/to/microduck_rl \
  --policy /path/to/velstand.onnx --policy /path/to/plus30_block4.onnx
```

部署前代码备份：`/root/duck-race/data/deployment-backups/pre-quaternion-20261202.tgz`。
