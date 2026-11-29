# Phase 0 数据源验证

将项目根目录的 `.env.example` 复制为 `.env`，填入高德开放平台应用 `travel-agent` 的 Web 服务 Key（`agent-server`）、JS API Key（`agent-web`）和对应的 JS 安全密钥。也可直接设置同名进程环境变量。

配置完成后，先建立 MCP 会话并获取实际工具列表与参数 Schema。业务测试及地图页面依赖该结果。阶段状态见 [验证记录](results/report.md) 和 [摘要](results/summary.json)。

## 安装与运行

从项目根目录执行：

```sh
python3 -m venv .venv
.venv/bin/pip install -r poc/requirements.txt
.venv/bin/python poc/amap_mcp/run_tests.py
.venv/bin/python poc/amap_mcp/sample.py
```

第一条 Python 测试命令只做会话和 Schema 验证。第二条发送真实业务请求，遇到 Key 平台不匹配即停止。证据写到本地 `poc/results/raw/`。地图验证使用本轮保存的真实 POI 样本。

## 本轮结果和本地地图

阶段结论见 [验证报告](results/report.md) 和 [结构化摘要](results/summary.json)。原始记录按轮次保存。累计 86 次业务调用及地图初始化，剩余 14 次。复跑前先按剩余预算选择单条验证，完整采样会超出预算。

使用已保存的真实 POI 启动地图验证：

```sh
.venv/bin/python poc/amap_map/server.py
```

在浏览器打开 http://127.0.0.1:8765/ 。浏览器使用 JS API Key 初始化，高德安全密钥只由本地代理附加到上游请求。点击标记查看真实名称和地址，橙色虚线表示访问顺序。
