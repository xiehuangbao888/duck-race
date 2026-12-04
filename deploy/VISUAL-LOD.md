> 2026-12-02 外观回退说明：用户反馈减面和合批后的颜色及细节不理想，当前浏览器已恢复原始网格、逐部件原色材质，不再启用本文的 LOD 路径。本文保留为历史实验记录。

# 显示网格优化（2026-12-02）

仅浏览器使用的显示资源改变。MuJoCo XML、STL 原件、BAM、ONNX、物理步长、碰撞平面和完赛判定均未修改。

原始显示网格为每鸭 796844 三角面、70 个部件。三个 LOD 保持部件顺序与颜色，分别为近景 244228、中景 57883、远景 18217 三角面。近景使用保守的二次误差减面，中远景增加顶点聚类；远处小细节会简化。法线离线生成。

`static/duck-lod-v1.json.gz` 是预压缩显示资源（2057556 字节），解压 JSON 为 6357178 字节。原始显示 JSON 约 22.15 MB、gzip 约 6.9 MB。新增 `/static/duck-lod-v1.json` 接口设置 Content-Encoding:gzip 和长期缓存；修改资源需改文件版本名，不能覆盖已发布 v1。前端加载一次复用，不再为每次策略导入重新请求原始网格。

每只鸭子的每个 LOD 使用一个 Three.js BatchedMesh，逐部件矩阵、颜色通过实例数据更新。仅一档可见，切换有距离滞回；精细模式提高距离阈值。WEBGL_multi_draw 可用时合批收益最大，不支持时由 Three.js 兼容绘制；网格减面仍有效。

验证：13 项 Python 测试通过；新增 LOD 网格索引、法线、距离滞回、合批变换、可见性与释放测试通过，Worker 和上传测试通过。云端三鸭静态大厅浏览器验证无控制台错误：跟随视角共 361422 三角面、全场共 56079 三角面，两种视角均 14 次渲染调用；当时约 60 FPS。这不是不同设备或运动中持续帧率保证。测试玩家已清理，未进行冲线，也未修改历史纪录。

复现构建（构建工具不需要安装到生产运行环境）：

```bash
uv venv --python 3.12 .tools/lod-env
uv pip install --python .tools/lod-env/bin/python fast-simplification==0.2.0 numpy==2.4.1
# source.json.gz 是 /api/geometry 导出的原始网格快照
.tools/lod-env/bin/python tools/build_visual_lods.py source.json.gz static/duck-lod-v1.json.gz
node tests/test_visual_lod.mjs
```

模型来源与署名：Pollen Robotics, https://github.com/pollen-robotics/microduck_rl 。显示网格为原模型的简化衍生版，仍遵循 CC BY-NC-SA 4.0，完整说明随 `static/MICRODUCK-MODELS-LICENSE.md` 保留。原始源快照 SHA256 存在显示资源中。
